"""Scheduling on Google Meet against a temporary engagement: what Google is asked, what guests receive, what the
engagement state holds afterwards, and how the autonomy level decides. No network, no real credentials."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from horus_calendar import service as cal_service
from horus_calendar.errors import ApprovalRequired, CalendarError, NotConfigured
from horus_calendar.service import Scheduler, new_event_id, parse_start
from horus_calendar.wording import LRM, PDF, RLE, RLM
from test_calendar_support import (  # noqa: F401  (fixtures are used by name)
    GOOGLE_USER, NOW, START, START_UTC, Clock, FakeMail, FakeSmtp, World, add_meeting, make_settings, no_outside_world, rsa_key, supervisor, svc, world,
)

AR_TITLE = "الاجتماع الافتتاحي للمشروع"
AR_AGENDA = ["استعراض أهداف المشروع", "الاتفاق على خطة العمل"]
GUESTS = ["pm@example.gov", "expert@example.gov"]


def scheduler(svc, world, tmp_path, *, google="oauth", zoom=False, mail=True, operator="operator@example.org", clock=None, rsa_key=None, **overrides) -> Scheduler:
    settings = make_settings(tmp_path, rsa_key, google=google, zoom=zoom, operator=operator, **overrides)
    smtp = FakeSmtp()
    sched = Scheduler(svc.store.workspace, settings=settings, http=world.http(), clock=clock or Clock(), mail_settings=FakeMail() if mail else FakeMail(user="", app_password=""), smtp_factory=smtp)
    sched.smtp = smtp  # type: ignore[attr-defined]
    return sched


def bare(text: str) -> str:
    for mark in (RLM, RLE, PDF, LRM):
        text = text.replace(mark, "")
    return text


def calendar_json(svc, meeting_id="MTG-001") -> dict:
    return json.loads((svc.store.workspace / "meetings" / meeting_id / "calendar.json").read_text(encoding="utf-8"))


def approvals(svc) -> list[dict]:
    return sorted(svc.store.iter_records("approvals"), key=lambda a: a["id"])


def set_level(svc, level: str) -> None:
    supervisor(svc).set_autonomy(levels={"meeting_scheduling": level})


# ---- create on Google Meet -------------------------------------------------------------------------------
def test_create_asks_google_for_a_meet_link_then_invites_the_guests_once(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA)

    assert result["ok"] and result["platform"] == "meet" and result["invites_sent"] == 2
    assert result["join_url"].startswith("https://meet.google.com/") and result["event_id"].startswith("horus")
    assert result["invited"] == GUESTS and result["autonomy_level"] == "notify" and result["language"] == "ar"

    insert = world.named("POST", "/calendars/primary/events")[0]
    assert insert["params"] == {"conferenceDataVersion": "1", "sendUpdates": "none"}
    body = insert["json"]
    assert body["id"] == result["event_id"] and body["summary"] == AR_TITLE
    assert body["start"] == {"dateTime": "2026-12-20T08:00:00Z", "timeZone": "Africa/Cairo"} and body["end"] == {"dateTime": "2026-12-20T09:00:00Z", "timeZone": "Africa/Cairo"}
    request = body["conferenceData"]["createRequest"]
    assert request["conferenceSolutionKey"] == {"type": "hangoutsMeet"} and len(request["requestId"]) == 32
    assert "attendees" not in body and "description" not in body  # nobody hears of the entry before the link exists
    assert body["extendedProperties"]["private"]["horusMeeting"] == "MTG-001"

    invite = world.named("PATCH", f"/events/{result['event_id']}")[0]
    assert invite["params"] == {"conferenceDataVersion": "1", "sendUpdates": "all"}
    assert [a["email"] for a in invite["json"]["attendees"]] == GUESTS and invite["json"]["attendees"][0]["displayName"] == "Guest 1"
    assert len(world.notifications) == 1 and world.notifications[0]["to"] == GUESTS  # one email per guest, with the link in it


def test_the_invitation_is_formal_arabic_with_the_link_and_no_internal_text(svc, world, tmp_path):
    add_meeting(svc)
    result = scheduler(svc, world, tmp_path, mail_from_address="hello@example.org").schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA, message="نود في هذا الاجتماع الاتفاق على نطاق العمل.")
    sent = world.notifications[0]
    assert sent["summary"] == AR_TITLE
    text = sent["description"]
    plain = bare(text)
    assert plain.startswith("تحية طيبة وبعد،")
    assert "نتشرف بدعوة سيادتكم لحضور الاجتماع الافتتاحي للمشروع، وذلك يوم الأحد الموافق 20 ديسمبر 2026 في تمام الساعة 10:00 صباحًا بتوقيت القاهرة، ولمدة ساعة واحدة، عبر منصة Google Meet." in plain
    assert "نود في هذا الاجتماع الاتفاق على نطاق العمل." in plain
    assert "أولًا: استعراض أهداف المشروع" in plain and "ثانيًا: الاتفاق على خطة العمل" in plain
    assert "وكيل ذكاء اصطناعي يشارك في الاجتماع ويتولى إعداد محضره" in plain
    assert "وتفضلوا بقبول فائق الاحترام والتقدير،" in plain
    lines = text.splitlines()
    assert result["join_url"] in lines and "hello@example.org" in lines  # the link and the address stand alone on their lines
    for line in lines:  # every Arabic line carries its own direction, so Latin words cannot reorder it
        if any("؀" <= ch <= "ۿ" for ch in line):
            assert line.startswith(RLM + RLE) and line.endswith(PDF)
    assert "Internal purpose" not in text and "MTG-001" not in text and "Kick-off with the ministry" not in text


def test_the_engagement_state_holds_the_meeting_and_the_audit_trail(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)

    meeting = svc.get("meetings", "MTG-001")
    assert meeting["status"] == "scheduled" and meeting["platform"] == "meet" and meeting["join_url"] == result["join_url"] and meeting["mode"] == "virtual"
    assert meeting["scheduled_at"] == START_UTC and meeting["time_budget_min"] == 60 and meeting["duration_min"] is None
    block = meeting["scheduling"]
    assert block["status"] == "awaiting_reply" and block["organiser"] == "horus" and block["calendar_event_id"] == result["event_id"]
    assert block["selected_slot"]["start"] == START_UTC and block["selected_slot"]["end"] == START_UTC + timedelta(hours=1) and block["selected_slot"]["timezone"] == "Africa/Cairo"

    records = approvals(svc)
    assert len(records) == 1
    audit = records[0]
    assert audit["status"] == "not_required" and audit["action_class"] == "meeting_scheduling" and audit["target"]["id"] == "MTG-001"
    assert "Scheduled MTG-001" in audit["summary"] and "pm@example.gov" in audit["summary"]
    assert block["approval"] == audit["id"] == result["approval"]

    kept = calendar_json(svc)
    assert kept["state"] == "scheduled" and kept["event_id"] == result["event_id"] and kept["conference"]["join_url"] == result["join_url"]
    assert kept["conference"]["access_type"] == "OPEN" and kept["invite_channel"] == "google_calendar" and kept["event"]["account"] == GOOGLE_USER
    assert [g["email"] for g in kept["attendees"]] == GUESTS and kept["invitation"]["title"] == AR_TITLE and "draft" not in kept
    assert kept["history"][0]["action"] == "create" and kept["history"][0]["approval"] == audit["id"]
    assert kept["sync"]["approval_done"] and kept["sync"]["record_done"]


def test_the_room_is_opened_so_guests_and_the_notetaker_are_not_kept_waiting(svc, world, tmp_path):
    add_meeting(svc)
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    code = result["join_url"].rsplit("/", 1)[1]
    assert world.spaces[code]["config"]["accessType"] == "OPEN"
    assert world.named("PATCH", "/v2/spaces/")[0]["params"] == {"updateMask": "config.accessType"}
    assert result["warnings"] == []


def test_a_restricted_room_is_possible_and_says_what_it_means_for_the_notetaker(svc, world, tmp_path):
    add_meeting(svc)
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE, access_type="restricted")
    assert world.spaces[result["join_url"].rsplit("/", 1)[1]]["config"]["accessType"] == "RESTRICTED"
    assert any("restricted to invited guests" in w for w in result["warnings"])


def test_a_pending_meet_link_is_waited_for(svc, world, tmp_path):
    add_meeting(svc)
    world.pending_reads = 3
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["join_url"].startswith("https://meet.google.com/")
    assert world.sleeps == [1, 1, 2] and len(world.named("GET", f"/events/{result['event_id']}")) == 3
    assert len(world.notifications) == 1


def test_a_link_that_stays_pending_stops_before_anyone_is_told_and_the_next_run_continues(svc, world, tmp_path):
    add_meeting(svc)
    world.pending_reads = 1000
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "conference_pending" and "No guest has been told" in caught.value.message and "same command again" in caught.value.hint
    assert sum(world.sleeps) == 60 and world.notifications == []
    assert svc.get("meetings", "MTG-001")["status"] == "proposed" and svc.get("meetings", "MTG-001")["join_url"] is None
    draft = calendar_json(svc)["draft"]
    assert draft["event_id"] == caught.value.detail["event_id"] and approvals(svc) == []

    world.pending_reads = 1  # Google finishes the link a little later
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["event_id"] == draft["event_id"] and len(world.events) == 1  # the same entry, not a second one
    assert len(world.notifications) == 1 and result["invites_sent"] == 2
    assert svc.get("meetings", "MTG-001")["status"] == "scheduled"


def test_a_failed_meet_link_is_asked_for_once_more_with_a_new_request_id(svc, world, tmp_path):
    add_meeting(svc)
    world.conference_fails = 1
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    first = world.named("POST", "/calendars/primary/events")[0]["json"]["conferenceData"]["createRequest"]["requestId"]
    again = [c for c in world.named("PATCH", f"/events/{result['event_id']}") if "conferenceData" in c["json"]]
    assert len(again) == 1 and again[0]["json"]["conferenceData"]["createRequest"]["requestId"] != first and again[0]["params"]["sendUpdates"] == "none"
    assert result["join_url"].startswith("https://meet.google.com/") and len(world.notifications) == 1


def test_a_meet_link_that_cannot_be_made_is_explained_and_nobody_is_told(svc, world, tmp_path):
    add_meeting(svc)
    world.conference_fails = 5
    with pytest.raises(CalendarError) as caught:
        scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "conference_failed" and "Google Meet is switched on" in caught.value.hint
    assert world.notifications == [] and svc.get("meetings", "MTG-001")["status"] == "proposed"


def test_running_create_again_creates_and_sends_nothing(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    calls = len(world.calls)
    second = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert second["already_scheduled"] is True and second["join_url"] == first["join_url"] and second["event_id"] == first["event_id"]
    assert len(world.calls) == calls and len(world.notifications) == 1 and len(approvals(svc)) == 1
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start="2026-12-21 10:00", title=AR_TITLE)
    assert caught.value.code == "already_scheduled" and "update command" in caught.value.hint


def test_a_run_cut_off_after_the_invitations_left_does_not_invite_twice(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    real, saves = sched.save_calendar, []

    def cut_off(meeting_id, data):
        saves.append(1)
        if len(saves) == 2:  # the first save stores the identifiers; the second would have stored the result
            raise RuntimeError("the Mac went to sleep")
        real(meeting_id, data)

    sched.save_calendar = cut_off  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert len(world.notifications) == 1 and svc.get("meetings", "MTG-001")["status"] == "proposed"

    sched.save_calendar = real  # type: ignore[method-assign]
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert len(world.events) == 1 and len(world.notifications) == 1  # Google already holds the guests: nothing is sent again
    assert result["invites_sent"] == 2 and svc.get("meetings", "MTG-001")["join_url"] == result["join_url"]


def test_a_failed_state_write_is_reported_loudly_and_repaired_by_the_next_command(svc, world, tmp_path, monkeypatch):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    original = Scheduler._write_record
    monkeypatch.setattr(Scheduler, "_write_record", lambda self, *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "state_write_failed" and "THE ACTION WAS CARRIED OUT" in caught.value.message and "Nothing needs to be sent again" in caught.value.hint
    assert svc.get("meetings", "MTG-001")["status"] == "proposed" and len(world.notifications) == 1

    monkeypatch.setattr(Scheduler, "_write_record", original)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["already_scheduled"] and "was completed" in result["note"]
    assert svc.get("meetings", "MTG-001")["status"] == "scheduled" and len(world.notifications) == 1 and len(approvals(svc)) == 1


# ---- who is invited, and in which words ------------------------------------------------------------------
def test_a_guest_without_an_email_address_stops_the_run_with_instructions(svc, world, tmp_path):
    add_meeting(svc, emails=("pm@example.gov", None))
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "guest_without_email" and "Guest 2 has no email address" in caught.value.message and "--allow-missing-email" in caught.value.hint
    assert world.calls == []
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE, allow_missing_email=True)
    assert result["invited"] == ["pm@example.gov"] and any("Guest 2 has no email address and was not invited" in w for w in result["warnings"])


def test_guests_are_only_the_people_on_the_meeting_record(svc, world, tmp_path):
    add_meeting(svc, extra_participants=[{"name": "Observer", "role": "observer", "email": "observer@example.gov"}, {"name": "Second copy", "role": "stakeholder", "email": "PM@example.gov"}, {"name": "No address", "role": "supervisor"}])
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["invited"] == ["pm@example.gov", "expert@example.gov", "observer@example.gov"]  # Horus itself and the duplicate are left out
    assert any("No address has no email address on the meeting record and was not invited" in w for w in result["warnings"])
    with pytest.raises(CalendarError) as caught:
        add_meeting(svc, emails=(), title="Nobody")
        scheduler(svc, world, tmp_path).schedule("MTG-002", start=START, title=AR_TITLE)
    assert caught.value.code == "no_guests"


def test_a_title_that_is_not_arabic_is_replaced_by_the_standard_one_with_a_warning(svc, world, tmp_path):
    add_meeting(svc, agenda=[{"item": "Review objectives"}])
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START)
    assert world.notifications[0]["summary"] == "الاجتماع الافتتاحي"
    assert any("pass --title" in w for w in result["warnings"]) and any("pass --agenda" in w for w in result["warnings"])
    assert "Review objectives" not in world.notifications[0]["description"]


def test_an_english_engagement_gets_an_english_invitation(tmp_path, world):
    from horus_state.service import Service

    workspace = tmp_path / "english"
    workspace.mkdir()
    english = Service(workspace, actor="principal", session_id="test")
    english.init_engagement("TST-2026-002", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="en")
    add_meeting(english, agenda=[{"item": "Review the objectives"}, {"item": "Agree the workplan"}])
    result = scheduler(english, world, tmp_path).schedule("MTG-001", start=START)
    text = world.notifications[0]["description"]
    assert result["language"] == "en" and world.notifications[0]["summary"] == "Kick-off with the ministry"
    assert "We are pleased to invite you to the meeting “Kick-off with the ministry” on Sunday 20 December 2026 at 10:00 Cairo time, for one hour, on Google Meet." in text
    assert "1. Review the objectives" in text and "Horus is an AI agent" in text and RLM not in text and "Internal purpose" not in text


def test_times_are_read_in_cairo_time_and_checked(svc, world, tmp_path):
    assert parse_start("2026-12-20 10:00", "Africa/Cairo") == datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)
    assert parse_start("2026-07-20T10:00", "Africa/Cairo") == datetime(2026, 7, 20, 7, 0, tzinfo=timezone.utc)  # summer time
    assert parse_start("2026-12-20T10:00:00+03:00", "Africa/Cairo") == datetime(2026, 12, 20, 7, 0, tzinfo=timezone.utc)
    for bad in ("next Sunday", "2026-12-20"):
        with pytest.raises(CalendarError) as caught:
            parse_start(bad, "Africa/Cairo")
        assert caught.value.code == "bad_time" and "2026-12-20 10:00" in caught.value.hint
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", title=AR_TITLE)
    assert caught.value.code == "no_time" and "--start" in caught.value.hint
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start="2026-12-13 11:00", title=AR_TITLE)
    assert caught.value.code == "time_passed"
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE, timezone_name="Africa/Kairo")
    assert "time zone" in caught.value.message
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-9", start=START)
    assert caught.value.code == "meeting_not_found"
    assert world.calls == []


def test_the_slot_chosen_on_the_record_is_used_when_no_time_is_given(svc, world, tmp_path):
    add_meeting(svc, scheduling={"status": "slots_proposed", "selected_slot": {"start": "2026-12-22T09:00:00+00:00", "end": "2026-12-22T09:45:00+00:00", "timezone": "Africa/Cairo"}})
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", title=AR_TITLE)
    assert result["start"] == "2026-12-22T09:00:00+00:00" and result["end"] == "2026-12-22T09:45:00+00:00"
    assert "ولمدة 45 دقيقة" in bare(world.notifications[0]["description"])


def test_a_link_from_someone_else_is_not_replaced_without_being_told_to(svc, world, tmp_path):
    add_meeting(svc, join_url="https://teams.microsoft.com/l/meetup-join/abc", platform="teams", status="scheduled", scheduled_at="2026-12-20T08:00:00+00:00")
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "already_has_link" and "--replace-existing" in caught.value.hint and world.calls == []
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE, replace_existing=True)
    assert result["platform"] == "meet" and svc.get("meetings", "MTG-001")["join_url"] == result["join_url"]


def test_nothing_is_attempted_when_google_is_not_connected(svc, world, tmp_path):
    add_meeting(svc)
    with pytest.raises(NotConfigured) as caught:
        scheduler(svc, world, tmp_path, google=None).schedule("MTG-001", start=START, title=AR_TITLE)
    assert "Google Calendar is not connected" in caught.value.message and "configure-calendar" in caught.value.message
    assert world.calls == [] and approvals(svc) == []


def test_a_dry_run_shows_the_invitation_and_touches_nothing(svc, world, tmp_path):
    add_meeting(svc)
    result = scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA, dry_run=True)
    assert result["dry_run"] and result["would_invite"] == GUESTS and result["platform"] == "meet" and result["not_configured"] == []
    assert "نتشرف بدعوة سيادتكم" in result["invitation_text"] and "يضاف الرابط عند إنشاء الاجتماع" in result["invitation_text"]
    assert world.calls == [] and approvals(svc) == [] and not (svc.store.workspace / "meetings" / "MTG-001").exists()


# ---- autonomy ------------------------------------------------------------------------------------------
def test_at_notify_the_operator_is_told_by_email(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["operator_notified"] is True
    sender, recipients, message = sched.smtp.outbox[0]
    assert recipients == ["operator@example.org"] and sender == "horus@example.org" and len(sched.smtp.outbox) == 1
    assert message["Subject"] == f"Horus scheduled a meeting: {AR_TITLE}"
    body = message.get_content()
    assert result["join_url"] in body and "pm@example.gov, expert@example.gov" in body and "autonomy level: notify" in body and result["approval"] in body


def test_at_notify_without_an_operator_address_the_result_says_so(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path, operator=None)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["operator_notified"] is False and sched.smtp.outbox == []
    assert any("HORUS_OPERATOR_EMAIL is not set" in w for w in result["warnings"])
    assert svc.get("meetings", "MTG-001")["status"] == "scheduled"  # telling the operator is best effort: the meeting stands


def test_at_auto_nobody_is_emailed_but_the_audit_record_is_written(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "auto")
    sched = scheduler(svc, world, tmp_path)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["autonomy_level"] == "auto" and result["operator_notified"] is None and sched.smtp.outbox == []
    assert [a["status"] for a in approvals(svc)] == ["not_required"]


def test_at_approve_nothing_happens_until_the_supervisor_approves(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "approve")
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(ApprovalRequired) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA)
    stop = caught.value
    request = approvals(svc)[0]
    assert stop.approval_id == request["id"] and request["status"] == "pending" and request["action_class"] == "meeting_scheduling"
    assert "nothing was created or sent" in stop.message and f"horus approve {request['id']}" in stop.hint
    assert "Schedule MTG-001" in request["summary"] and "pm@example.gov" in request["summary"] and "invitation.txt" in request["summary"]
    assert world.calls == [] and svc.get("meetings", "MTG-001")["status"] == "proposed"
    preview = (svc.store.workspace / "meetings" / "MTG-001" / "invitation.txt").read_text(encoding="utf-8")
    assert "نتشرف بدعوة سيادتكم" in preview and "pm@example.gov" in preview and "استعراض أهداف المشروع" in preview

    with pytest.raises(ApprovalRequired) as caught:  # asking again does not pile up requests
        sched.schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA)
    assert caught.value.approval_id == request["id"] and "still pending" in caught.value.message and len(approvals(svc)) == 1

    supervisor(svc).decide_approval(request["id"], "approved", note="go ahead")
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA)
    assert result["ok"] and result["approval"] == request["id"] and result["autonomy_level"] == "approve" and result["invites_sent"] == 2
    assert result["operator_notified"] is None and sched.smtp.outbox == []
    assert [a["status"] for a in approvals(svc)] == ["approved"]  # no second record: the action rides on the approval
    meeting = svc.get("meetings", "MTG-001")
    assert meeting["status"] == "scheduled" and meeting["scheduling"]["approval"] == request["id"]
    assert calendar_json(svc)["history"][-1]["approval"] == request["id"]


def test_an_approval_covers_exactly_what_was_shown_to_the_supervisor(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "approve")
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(ApprovalRequired) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    first = caught.value.approval_id
    supervisor(svc).decide_approval(first, "approved")
    with pytest.raises(ApprovalRequired) as caught:  # another time than the one approved
        sched.schedule("MTG-001", start="2026-12-21 10:00", title=AR_TITLE)
    assert caught.value.approval_id != first and first in caught.value.message and "different time, guest list or wording" in caught.value.message
    assert world.calls == [] and len(approvals(svc)) == 2
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)  # the approved request itself still goes through
    assert result["approval"] == first


def test_a_rejected_request_stops_and_a_changed_one_is_put_again(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "approve")
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(ApprovalRequired) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    supervisor(svc).decide_approval(caught.value.approval_id, "rejected", note="the minister is travelling")
    with pytest.raises(ApprovalRequired) as caught:
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "approval_rejected" and "the minister is travelling" in caught.value.message
    with pytest.raises(ApprovalRequired) as caught:
        sched.schedule("MTG-001", start="2026-12-27 10:00", title=AR_TITLE)
    assert caught.value.code == "approval_required" and len(approvals(svc)) == 2 and world.calls == []


def test_an_approval_given_by_hand_is_honoured_and_used_once(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "approve")
    by_hand = svc.request_approval({"collection": "meetings", "id": "MTG-001"}, "meeting_scheduling", "Schedule the kick-off")
    supervisor(svc).decide_approval(by_hand["id"], "approved")
    sched = scheduler(svc, world, tmp_path)
    result = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    assert result["approval"] == by_hand["id"]
    with pytest.raises(ApprovalRequired) as caught:  # moving the meeting is a new action and needs its own approval
        sched.update("MTG-001", start="2026-12-21 11:00")
    assert caught.value.approval_id not in (None, by_hand["id"]) and len(world.notifications) == 1
    preview = (svc.store.workspace / "meetings" / "MTG-001" / "invitation.txt").read_text(encoding="utf-8")
    assert "نتشرف بالإفادة بتعديل موعد" in preview and result["join_url"] in preview
    supervisor(svc).decide_approval(caught.value.approval_id, "approved")
    moved = sched.update("MTG-001", start="2026-12-21 11:00")
    assert moved["rescheduled"] and moved["approval"] == caught.value.approval_id


def test_at_human_horus_prepares_the_text_and_stops(svc, world, tmp_path):
    add_meeting(svc)
    set_level(svc, "human")
    with pytest.raises(ApprovalRequired) as caught:
        scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "human_only" and "invitation.txt" in caught.value.hint and "meeting_scheduling=notify" in caught.value.hint
    assert world.calls == [] and approvals(svc) == []


def test_a_paused_engagement_schedules_nothing(svc, world, tmp_path):
    add_meeting(svc)
    supervisor(svc).pause("holding everything")
    with pytest.raises(ApprovalRequired) as caught:
        scheduler(svc, world, tmp_path).schedule("MTG-001", start=START, title=AR_TITLE)
    assert caught.value.code == "paused" and "horus resume" in caught.value.hint and world.calls == []


# ---- update and reschedule ---------------------------------------------------------------------------------
def test_moving_a_meeting_tells_the_guests_and_updates_the_state(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE, agenda=AR_AGENDA)
    world.answer(first["event_id"], "pm@example.gov", "accepted")
    sched.status("MTG-001")
    result = sched.reschedule("MTG-001", "2026-12-21 11:30", reason="لتعارض الموعد السابق مع التزام آخر.")
    assert result["changed"] and result["rescheduled"] and result["invites_sent"] == 2 and result["join_url"] == first["join_url"]
    patch = world.named("PATCH", f"/events/{first['event_id']}")[-1]
    assert patch["params"]["sendUpdates"] == "all"
    assert patch["json"]["start"] == {"dateTime": "2026-12-21T09:30:00Z", "timeZone": "Africa/Cairo"} and patch["json"]["end"]["dateTime"] == "2026-12-21T10:30:00Z"
    assert "attendees" not in patch["json"] and "conferenceData" not in patch["json"]  # the same link, the same guests
    text = bare(patch["json"]["description"])
    assert "نتشرف بالإفادة بتعديل موعد الاجتماع الافتتاحي للمشروع ليكون يوم الاثنين الموافق 21 ديسمبر 2026 في تمام الساعة 11:30 صباحًا بتوقيت القاهرة" in text
    assert "لتعارض الموعد السابق مع التزام آخر." in text and first["join_url"] in text and "أولًا: استعراض أهداف المشروع" in text
    assert world.notifications[-1]["kind"] == "update" and world.notifications[-1]["to"] == GUESTS

    meeting = svc.get("meetings", "MTG-001")
    assert meeting["scheduled_at"] == datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc) and meeting["status"] == "scheduled"
    assert meeting["scheduling"]["selected_slot"]["start"] == datetime(2026, 12, 21, 9, 30, tzinfo=timezone.utc) and meeting["scheduling"]["status"] == "awaiting_reply"
    records = approvals(svc)
    assert [a["status"] for a in records] == ["not_required", "not_required"] and "Moved MTG-001" in records[1]["summary"]
    kept = calendar_json(svc)
    assert [h["action"] for h in kept["history"]] == ["create", "status", "rescheduled"] and kept["history"][-1]["previous_start"] == "2026-12-20T08:00:00+00:00"
    assert [g["response"] for g in kept["attendees"]] == ["needsAction", "needsAction"]  # a new time needs new answers
    assert sched.smtp.outbox[-1][2]["Subject"] == f"Horus moved a meeting: {AR_TITLE}"


def test_an_update_that_changes_nothing_sends_nothing(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    sched.schedule("MTG-001", start=START, title=AR_TITLE)
    calls, notes = len(world.calls), len(world.notifications)
    result = sched.update("MTG-001", start=START)
    assert result["changed"] is False and result["invites_sent"] == 0 and "nothing was sent" in result["note"]
    assert len(world.calls) == calls and len(world.notifications) == notes and len(approvals(svc)) == 1


def test_a_new_participant_on_the_record_is_added_and_earlier_answers_are_kept(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    world.answer(first["event_id"], "pm@example.gov", "accepted")
    meeting = svc.get("meetings", "MTG-001")
    svc.update("meetings", "MTG-001", {"participants": meeting["participants"] + [{"name": "Legal adviser", "role": "stakeholder", "email": "legal@example.gov"}]})
    result = sched.update("MTG-001", message="نرجو الاطلاع على المذكرة المرفقة قبل الاجتماع.")
    assert result["changed"] and not result["rescheduled"] and result["invited"] == GUESTS + ["legal@example.gov"]
    patch = world.named("PATCH", f"/events/{first['event_id']}")[-1]["json"]
    assert [(a["email"], a["responseStatus"]) for a in patch["attendees"]] == [("pm@example.gov", "accepted"), ("expert@example.gov", "needsAction"), ("legal@example.gov", "needsAction")]
    assert "start" not in patch and "نرجو الاطلاع على المذكرة المرفقة قبل الاجتماع." in bare(patch["description"])
    assert "نتشرف بدعوة سيادتكم" in bare(patch["description"])  # not a change of time, so the wording stays an invitation


def test_update_needs_a_meeting_that_horus_scheduled_and_an_entry_that_still_exists(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError) as caught:
        sched.update("MTG-001", start=START)
    assert caught.value.code == "not_scheduled" and "create command first" in caught.value.hint
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    world.events[first["event_id"]]["status"] = "cancelled"  # someone deleted the entry by hand in Google Calendar
    with pytest.raises(CalendarError) as caught:
        sched.update("MTG-001", start="2026-12-21 11:00")
    assert caught.value.code == "event_missing" and "cancel command" in caught.value.hint


# ---- cancel --------------------------------------------------------------------------------------------
def test_cancelling_tells_the_guests_and_closes_the_record(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    result = sched.cancel("MTG-001", reason="postponed by the ministry")
    assert result["cancelled"] and result["guests_told"] == 2 and result["operator_notified"] is True and result["warnings"] == []
    delete = world.named("DELETE", f"/events/{first['event_id']}")[0]
    assert delete["params"] == {"sendUpdates": "all"} and world.notifications[-1]["kind"] == "cancel" and world.notifications[-1]["to"] == GUESTS
    meeting = svc.get("meetings", "MTG-001")
    assert meeting["status"] == "cancelled" and meeting["join_url"] is None and meeting["scheduling"]["status"] == "cancelled"
    assert [a["status"] for a in approvals(svc)] == ["not_required", "not_required"] and "Cancelled MTG-001" in approvals(svc)[1]["summary"]
    assert calendar_json(svc)["state"] == "cancelled" and calendar_json(svc)["history"][-1]["action"] == "cancel"

    again = sched.cancel("MTG-001")
    assert again["already_cancelled"] and len(world.named("DELETE", "/events/")) == 1

    renewed = sched.schedule("MTG-001", start="2026-12-27 10:00", title=AR_TITLE)  # a cancelled meeting can be scheduled afresh
    assert renewed["event_id"] != first["event_id"] and svc.get("meetings", "MTG-001")["status"] == "scheduled" and len(world.notifications) == 3


def test_cancel_has_nothing_to_do_for_a_meeting_horus_did_not_schedule(svc, world, tmp_path):
    add_meeting(svc)
    with pytest.raises(CalendarError) as caught:
        scheduler(svc, world, tmp_path).cancel("MTG-001")
    assert caught.value.code == "not_scheduled" and "ask them to cancel it" in caught.value.hint and world.calls == []


def test_cancelling_a_half_made_meeting_removes_it_quietly(svc, world, tmp_path):
    add_meeting(svc)
    world.pending_reads = 1000
    sched = scheduler(svc, world, tmp_path)
    with pytest.raises(CalendarError):
        sched.schedule("MTG-001", start=START, title=AR_TITLE)
    result = sched.cancel("MTG-001")
    assert result["cancelled"] and result["guests_told"] == 0
    assert world.named("DELETE", "/events/")[0]["params"] == {"sendUpdates": "none"} and world.notifications == []
    assert "draft" not in calendar_json(svc) and svc.get("meetings", "MTG-001")["status"] == "proposed"


def test_an_entry_already_deleted_by_hand_is_closed_with_a_note(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    del world.events[first["event_id"]]
    result = sched.cancel("MTG-001")
    assert result["cancelled"] and result["guests_told"] == 0 and "already gone" in result["warnings"][0]
    assert svc.get("meetings", "MTG-001")["status"] == "cancelled"


# ---- status --------------------------------------------------------------------------------------------
def test_status_reads_the_guests_answers_and_confirms_the_meeting(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    before = sched.status("MTG-001")
    assert before["scheduled_by_horus"] and before["responses"] == {"accepted": 0, "declined": 0, "tentative": 0, "needsAction": 2} and before["confirmed"] is False

    world.answer(first["event_id"], "pm@example.gov", "accepted")
    after = sched.status("MTG-001")
    assert after["responses"]["accepted"] == 1 and after["confirmed"] is True and after["join_url"] == first["join_url"]
    assert {a["email"]: a["response"] for a in after["attendees"]} == {"pm@example.gov": "accepted", "expert@example.gov": "needsAction"}
    meeting = svc.get("meetings", "MTG-001")
    assert meeting["scheduling"]["status"] == "confirmed" and meeting["scheduling"]["selected_slot"]["status"] == "accepted" and meeting["scheduling"]["calendar_event_id"] == first["event_id"]

    world.answer(first["event_id"], "expert@example.gov", "declined")
    declined = sched.status("MTG-001")
    assert declined["confirmed"] is False and any("Declined: Guest 2" in w for w in declined["warnings"])
    assert svc.get("meetings", "MTG-001")["scheduling"]["status"] == "awaiting_reply"
    assert [h["action"] for h in calendar_json(svc)["history"]] == ["create", "status", "status", "status"]
    sched.status("MTG-001")
    assert len(calendar_json(svc)["history"]) == 4  # an unchanged answer is not logged again


def test_status_of_a_meeting_horus_did_not_schedule_and_of_a_deleted_entry(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    assert sched.status("MTG-001") == {"ok": True, "meeting": "MTG-001", "scheduled_by_horus": False, "state": "none", "meeting_status": "proposed", "join_url": None, "note": "Horus has not scheduled this meeting."}
    first = sched.schedule("MTG-001", start=START, title=AR_TITLE)
    del world.events[first["event_id"]]
    gone = sched.status("MTG-001")
    assert gone["event_missing"] and gone["confirmed"] is False and "deleted by hand" in gone["warnings"][0]


# ---- slots ---------------------------------------------------------------------------------------------
def test_slots_avoid_what_is_busy_on_the_calendar_and_in_the_engagement(svc, world, tmp_path):
    add_meeting(svc)
    add_meeting(svc, title="Another meeting", emails=(), status="scheduled", scheduled_at="2026-12-14T10:00:00+00:00", time_budget_min=60)  # Monday 12:00 Cairo
    world.busy = [(datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc), datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc))]  # Monday 10:00 to 11:00 Cairo
    sched = scheduler(svc, world, tmp_path)
    result = sched.slots("MTG-001", count=3, save=True)
    assert result["busy_source"] == "google_calendar" and result["duration_min"] == 60 and result["timezone"] == "Africa/Cairo"
    assert result["working_hours"] == {"days": ["mon", "tue", "wed", "thu", "sun"], "from": "09:00", "to": "17:00"}
    starts = [s["start"] for s in result["slots"]]
    # one a day at varied hours; on Monday the other meeting (12:00 to 13:00, with a quarter of an hour either side) is avoided
    assert starts == ["2026-12-14T13:30:00+02:00", "2026-12-15T12:00:00+02:00", "2026-12-16T14:00:00+02:00"]
    assert result["slots"][0]["text"] == "الاثنين 14 ديسمبر 2026، الساعة 1:30 ظهرًا بتوقيت القاهرة"
    block = svc.get("meetings", "MTG-001")["scheduling"]
    assert block["status"] == "slots_proposed" and len(block["proposed_slots"]) == 3 and block["proposed_slots"][0]["start"] == datetime(2026, 12, 14, 11, 30, tzinfo=timezone.utc)
    asked = world.named("POST", "/freeBusy")[0]["json"]
    assert asked["timeMin"] == "2026-12-14T10:00:00Z" and asked["items"] == [{"id": GOOGLE_USER}]  # a day's notice from now


# ---- invitations by email (Zoom without Google Calendar): the safeguards of horus send ---------------------------------
def test_an_email_invitation_passes_the_send_safeguards_and_is_recorded(svc, world, tmp_path):
    from horus_state import send as sending

    add_meeting(svc)
    set_level(svc, "auto")
    sched = scheduler(svc, world, tmp_path, google=None, zoom=True)
    result = sched.schedule("MTG-001", platform="zoom", start=START, title=AR_TITLE)
    assert result["invite_channel"] == "email" and result["invites_sent"] == 2
    _, recipients, message = sched.smtp.outbox[0]
    assert recipients == GUESTS + ["operator@example.org"] and "operator@" not in str(message["To"])  # a blind copy at every level, as horus send gives
    com = svc.get("communications", "COM-001")
    assert (com["direction"], com["status"], com["classification"], com["action_class"]) == ("outbound", "sent", "scheduling", "meeting_scheduling")
    assert com["to"] == GUESTS and com["external_ref"] == message["Message-ID"] and com["approval"] == result["approval"] and "MTG-001" in com["related"]
    assert result["join_url"] in bare((svc.store.workspace / com["body_path"]).read_text(encoding="utf-8"))
    assert sending.cap_problems(svc, ["pm@example.gov"])[1] == 1  # horus send counts the invitation in the daily caps
    assert sched.cancel("MTG-001")["guests_told"] == 2
    records = sorted(svc.store.iter_records("communications"), key=lambda c: c["id"])
    assert [c["summary"].split(" for ")[0] for c in records] == ["Calendar invitation", "Calendar cancellation"]
    assert not [issue for issue in svc.validate() if issue.get("rule") == 12]  # each one carries its audit record


def test_an_email_invitation_is_held_by_the_daily_caps_before_anything_is_made(svc, world, tmp_path):
    add_meeting(svc)
    add_meeting(svc, title="Second meeting", emails=("pm@example.gov",))
    supervisor(svc).update("engagement", None, {"settings": {"email": {"per_recipient_daily_cap": 1}}})
    sched = scheduler(svc, world, tmp_path, google=None, zoom=True)
    sched.schedule("MTG-001", platform="zoom", start=START, title=AR_TITLE)
    with pytest.raises(CalendarError) as held:
        sched.schedule("MTG-002", platform="zoom", start="2026-12-21 10:00", title=AR_TITLE)
    assert held.value.code == "mail_held" and "pm@example.gov has already received 1 emails" in held.value.message and "horus settings email" in held.value.hint
    assert len(world.zoom_meetings) == 1 and len(sched.smtp.outbox) == 1  # neither a Zoom meeting nor an email for the held one


def test_a_time_outside_the_working_week_is_said_and_kept(svc, world, tmp_path):
    add_meeting(svc)
    sched = scheduler(svc, world, tmp_path)
    friday = sched.schedule("MTG-001", start="2026-12-25 10:00", title=AR_TITLE, dry_run=True)["warnings"]
    assert any("falls on a Friday, outside the client's working week (Sunday to Thursday)" in w and "--start" in w for w in friday)
    late = sched.schedule("MTG-001", start="2026-12-20 16:30", title=AR_TITLE, dry_run=True)["warnings"]
    assert any("16:30 to 17:30 Cairo time, is outside working hours (09:00 to 17:00 Cairo time)" in w for w in late)
    assert not any("working" in w for w in sched.schedule("MTG-001", start=START, title=AR_TITLE, dry_run=True)["warnings"])
    saturday = sched.schedule("MTG-001", start="2026-12-26 11:00", title=AR_TITLE)  # a client may ask for it: Horus goes on
    assert any("falls on a Saturday" in w for w in saturday["warnings"]) and svc.get("meetings", "MTG-001")["status"] == "scheduled"


def test_check_offline_fails_when_no_meeting_can_be_created():
    from typer.testing import CliRunner

    from horus_calendar import cli as cal_cli

    result = CliRunner().invoke(cal_cli.app, ["check", "--offline"])
    assert result.exit_code == 1 and "Horus cannot create meetings yet" in result.output  # tools/check.sh reads the exit code


def test_slots_are_as_long_as_the_meeting_that_will_be_booked(svc, world, tmp_path):
    """A kick-off planned at 45 minutes (duration_min on the record, no time budget) is proposed and booked at 45
    minutes; before the E2E run found it, slots proposed the kind's default of 60 while create booked 45."""
    add_meeting(svc, duration_min=45)
    sched = scheduler(svc, world, tmp_path, google=None)
    assert sched.slots("MTG-001", start_from="2026-12-20", count=1)["duration_min"] == 45
    assert sched.schedule("MTG-001", platform="meet", start=START, dry_run=True)["duration_min"] == 45


def test_slots_without_google_use_the_engagement_only_and_say_so(svc, world, tmp_path):
    add_meeting(svc)
    result = scheduler(svc, world, tmp_path, google=None).slots(duration_min=45, start_from="2026-12-20", count=2, hours="10:00-13:00", weekdays="sun,tue")
    assert result["busy_source"] == "engagement_only" and "Google Calendar is not connected" in result["warnings"][0]
    assert [s["start"] for s in result["slots"]] == ["2026-12-20T10:00:00+02:00", "2026-12-22T12:00:00+02:00"]  # varied hours: 10:00, then 12:00
    assert result["working_hours"] == {"days": ["tue", "sun"], "from": "10:00", "to": "13:00"} and world.calls == []


# ---- plain functions and small helpers ---------------------------------------------------------------------
def test_the_operations_are_available_as_functions_of_workspace_and_meeting_id(svc, world, tmp_path):
    add_meeting(svc)
    common = dict(settings=make_settings(tmp_path), http=world.http(), clock=Clock(), mail_settings=FakeMail(), smtp_factory=FakeSmtp())
    workspace = svc.store.workspace
    made = cal_service.schedule(workspace, "MTG-001", start=START, title=AR_TITLE, **common)
    assert cal_service.status(workspace, "MTG-001", **common)["join_url"] == made["join_url"]
    assert cal_service.reschedule(workspace, "MTG-001", "2026-12-22 12:00", **common)["rescheduled"]
    assert cal_service.slots(workspace, "MTG-001", **common)["slots"]
    assert cal_service.cancel(workspace, "MTG-001", **common)["cancelled"]


def test_event_ids_fit_google_calendars_rules():
    ids = {new_event_id() for _ in range(50)}
    assert len(ids) == 50
    for value in ids:
        assert 5 <= len(value) <= 1024 and set(value) <= set("abcdefghijklmnopqrstuv0123456789")
