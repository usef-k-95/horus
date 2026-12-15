"""The email invitation (iCalendar and its MIME wrapping), the invitation wording, and free-time proposals.
The iCalendar text is read back with horus_mail's own parser. No network, no mail server."""

from __future__ import annotations

import smtplib
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from horus_calendar import ics, slots, wording
from horus_calendar.errors import CalendarError, NotConfigured
from horus_calendar.wording import LRM, PDF, RLE, RLM, InvitationInput, compose
from horus_mail.client import parse_ics
from test_calendar_support import FakeMail, FakeSmtp, no_outside_world  # noqa: F401

UTC = timezone.utc
CAIRO = ZoneInfo("Africa/Cairo")
START = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
ZOOM_LINK = "https://us06web.zoom.us/j/81234567891?pwd=abcDEF123.1"
AR_SUMMARY = "الاجتماع الافتتاحي لمشروع تطوير منظومة الفاتورة الإلكترونية للمنشآت الصغيرة والمتوسطة"
AR_TEXT = "تحية طيبة وبعد،\nنتشرف بدعوة سيادتكم لحضور الاجتماع؛ وذلك يوم الأحد، الموافق 20 ديسمبر 2026.\nرابط الانضمام:\n" + ZOOM_LINK


def sample(**changes) -> ics.CalendarObject:
    values = dict(
        uid="mtg-001-0a1b2c3d4e5f@example.org", sequence=0, start=START, end=START + timedelta(hours=1), summary=AR_SUMMARY, organizer_email="horus@example.org", organizer_name="Horus",
        attendees=[ics.Attendee("pm@example.gov", "الأستاذة منى عبد الله"), ics.Attendee("expert@example.gov", "Dr; Samir: \"Expert\", PhD"), ics.Attendee("plain@example.gov")],
        description=AR_TEXT, html_description="<p dir=\"rtl\">تحية طيبة وبعد،</p>", location=ZOOM_LINK, url=ZOOM_LINK, created=datetime(2026, 12, 13, 9, 0, tzinfo=UTC), stamp=datetime(2026, 12, 13, 10, 0, tzinfo=UTC),
    )
    values.update(changes)
    return ics.CalendarObject(**values)


# ---- iCalendar -----------------------------------------------------------------------------------------
def test_request_is_a_standard_invitation():
    text = ics.build_request(sample())
    lines = ics.unfold(text)
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR" and text.endswith("END:VCALENDAR\r\n")
    for needed in ("VERSION:2.0", "PRODID:-//Horus//horus_calendar 1.0//EN", "CALSCALE:GREGORIAN", "METHOD:REQUEST", "BEGIN:VEVENT", "UID:mtg-001-0a1b2c3d4e5f@example.org", "SEQUENCE:0",
                   "DTSTAMP:20261213T100000Z", "DTSTART:20261220T080000Z", "DTEND:20261220T090000Z", "STATUS:CONFIRMED", "TRANSP:OPAQUE", "ORGANIZER;CN=Horus:mailto:horus@example.org", "END:VEVENT"):
        assert needed in lines, needed
    attendee = next(line for line in lines if line.startswith("ATTENDEE") and "pm@example.gov" in line)
    assert "RSVP=TRUE" in attendee and "PARTSTAT=NEEDS-ACTION" in attendee and "ROLE=REQ-PARTICIPANT" in attendee and "CUTYPE=INDIVIDUAL" in attendee and attendee.endswith(":mailto:pm@example.gov")
    assert not any(line.startswith(("DTSTART;TZID", "BEGIN:VTIMEZONE")) for line in lines)  # times are in UTC: no time-zone block to get wrong


def test_lines_are_folded_by_octets_and_arabic_survives():
    text = ics.build_request(sample())
    raw = text.encode("utf-8")
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"") and b"\r" not in raw.replace(b"\r\n", b"")
    physical = raw.split(b"\r\n")
    assert max(len(line) for line in physical) <= 75
    assert any(line.startswith(b" ") for line in physical)  # the long Arabic lines were really folded
    for line in physical:
        line.decode("utf-8")  # no line was cut in the middle of a character
    assert f"SUMMARY:{AR_SUMMARY}" in ics.unfold(text)


def test_the_mail_packages_own_parser_reads_it_back():
    parsed = parse_ics(ics.build_request(sample()))
    assert parsed["uid"] == "mtg-001-0a1b2c3d4e5f@example.org" and parsed["summary"] == AR_SUMMARY and parsed["status"] == "CONFIRMED"
    assert parsed["dtstart"].startswith("20261220T080000Z") or parsed["dtstart"].startswith("2026-12-20T08:00")
    assert parsed["organizer"].lower().endswith("horus@example.org")
    assert [a["email"] for a in parsed["attendees"]] == ["pm@example.gov", "expert@example.gov", "plain@example.gov"]
    assert parsed["attendees"][0]["cn"] == "الأستاذة منى عبد الله" and parsed["attendees"][0]["partstat"] == "NEEDS-ACTION"
    assert all(ch not in parsed["attendees"][1]["cn"] for ch in ';:",')  # a name can never break the line's structure
    assert parsed["meeting_link"] == ZOOM_LINK and parsed["platform"] == "zoom" and parsed["location"] == ZOOM_LINK
    assert "نتشرف بدعوة سيادتكم لحضور الاجتماع" in parsed["description"] and "\n" in parsed["description"]


def test_text_is_escaped_and_unescaped_exactly():
    tricky = "a, b; c\\d\nsecond line"
    assert ics.escape_text(tricky) == "a\\, b\\; c\\\\d\\nsecond line"
    text = ics.build_request(sample(description=tricky, html_description=None))
    assert "DESCRIPTION:a\\, b\\; c\\\\d\\nsecond line" in ics.unfold(text)
    assert "X-ALT-DESC" not in text


def test_cancel_and_updates_keep_the_uid_and_raise_the_sequence():
    update = ics.build_request(sample(sequence=1, start=START + timedelta(days=1), end=START + timedelta(days=1, hours=1)))
    cancel = ics.build_cancel(sample(sequence=2))
    for text, method, sequence in ((update, "REQUEST", 1), (cancel, "CANCEL", 2)):
        lines = ics.unfold(text)
        assert f"METHOD:{method}" in lines and f"SEQUENCE:{sequence}" in lines and "UID:mtg-001-0a1b2c3d4e5f@example.org" in lines
    assert "STATUS:CANCELLED" in ics.unfold(cancel) and "RSVP=TRUE" not in ics.unfold(cancel)
    assert parse_ics(cancel)["status"] == "CANCELLED" and "DTSTART:20261221T080000Z" in ics.unfold(update)


def test_a_guests_reply_is_read():
    reply = (
        "BEGIN:VCALENDAR\r\nPRODID:-//Google Inc//Google Calendar 70.9054//EN\r\nVERSION:2.0\r\nMETHOD:REPLY\r\nBEGIN:VEVENT\r\nDTSTAMP:20261214T090000Z\r\n"
        "ORGANIZER;CN=Horus:mailto:horus@example.org\r\nUID:mtg-001-0a1b2c3d4e5f@example.org\r\nATTENDEE;CUTYPE=INDIVIDUAL;ROLE=REQ-PARTICIPANT;PARTSTAT=ACCEPTED;CN=Guest\r\n"
        "  One;X-NUM-GUESTS=0:mailto:PM@example.gov\r\nSEQUENCE:0\r\nSTATUS:CONFIRMED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    assert ics.read_reply(reply) == {"method": "REPLY", "uid": "mtg-001-0a1b2c3d4e5f@example.org", "sequence": 0, "replies": [{"email": "pm@example.gov", "partstat": "ACCEPTED"}]}


def test_addresses_are_checked():
    assert ics.valid_email("pm@example.gov") and ics.valid_email("first.last+tag@sub.example.gov.eg")
    for bad in ("", "pm", "pm@", "@example.gov", "pm@example", "a b@example.gov", "pm@example.gov\r\nBcc: x@example.org", "pm@exam ple.gov"):
        assert not ics.valid_email(bad), bad


# ---- the email that carries it ---------------------------------------------------------------------------
def build_message(method="REQUEST"):
    obj = sample()
    text = ics.build_cancel(obj) if method == "CANCEL" else ics.build_request(obj)
    message = ics.build_email(calendar_text=text, method=method, subject="دعوة | الاجتماع الافتتاحي | الأحد 20 ديسمبر 2026", plain=AR_TEXT, html="<div dir=\"rtl\">تحية طيبة وبعد،</div>",
                              from_address="horus@example.org", from_name="Horus", to=obj.attendees, language="ar", date=datetime(2026, 12, 13, 10, 0, tzinfo=UTC))
    return text, message


def test_the_email_is_a_calendar_invitation_that_mail_programs_recognise():
    text, message = build_message()
    assert message.get_content_type() == "multipart/mixed"
    assert [part.get_content_type() for part in message.walk()] == ["multipart/mixed", "multipart/alternative", "text/plain", "text/html", "text/calendar", "application/ics"]
    calendar = next(part for part in message.walk() if part.get_content_type() == "text/calendar")
    assert calendar.get_param("method") == "REQUEST" and calendar.get_param("charset").lower() == "utf-8"
    assert calendar.get_payload(decode=True) == text.encode("utf-8")  # byte for byte, CRLF kept
    attachment = next(part for part in message.walk() if part.get_content_type() == "application/ics")
    assert attachment.get_filename() == "invite.ics" and attachment.get_payload(decode=True) == text.encode("utf-8")
    assert message["From"] == "Horus <horus@example.org>" and "pm@example.gov" in message["To"] and "plain@example.gov" in message["To"]
    assert message["Bcc"] is None and message["Content-Language"] == "ar" and message["Message-ID"].endswith("@example.org>")
    assert str(message["Subject"]) == "دعوة | الاجتماع الافتتاحي | الأحد 20 ديسمبر 2026"
    wire = message.as_bytes()
    wire.decode("ascii")  # safe for any mail server: nothing but 7-bit characters on the wire
    assert max(len(line) for line in wire.split(b"\r\n")) <= 998
    plain = next(part for part in message.walk() if part.get_content_type() == "text/plain")
    assert plain.get_content().replace("\r\n", "\n").strip() == AR_TEXT


def test_guests_names_reach_mail_programs_exactly_as_written():
    import email
    from email import policy as email_policy

    guests = [ics.Attendee(email="salma.rifai@mof.example.gov", name="د. سلمى الرفاعي"), ics.Attendee(email="karim.najjar@mof.example.gov", name="م. كريم النجار"),
              ics.Attendee(email="omar@example.gov", name="Dr. Omar, Example"), ics.Attendee(email="plain@example.gov")]
    message = ics.build_email(calendar_text=ics.build_request(sample()), method="REQUEST", subject="دعوة", plain="نص", html=None, from_address="horus@example.org", from_name="Horus", to=guests)
    wire = message.as_bytes()
    read = email.message_from_bytes(wire, policy=email_policy.default)
    assert [(a.display_name, a.addr_spec) for a in read["To"].addresses] == [(g.name or "", g.email) for g in guests]  # no leading space on the second name
    head = wire.split(b"\r\n\r\n", 1)[0].decode("ascii")
    assert max(len(line) for line in head.split("\r\n")) <= 78 and [a.display_name for a in message["To"].addresses][1] == "م. كريم النجار"


def test_a_cancellation_email_says_cancel():
    _, message = build_message("CANCEL")
    calendar = next(part for part in message.walk() if part.get_content_type() == "text/calendar")
    assert calendar.get_param("method") == "CANCEL" and b"METHOD:CANCEL" in calendar.get_payload(decode=True)


def test_sending_uses_the_mailbox_settings_and_reports_refusals():
    _, message = build_message()
    smtp = FakeSmtp()
    smtp.refuse = {"plain@example.gov": (550, b"No such user")}
    outcome = ics.send_email(FakeMail(from_address="hello@example.org"), message, ["pm@example.gov", "expert@example.gov", "plain@example.gov", "pm@example.gov"], smtp_factory=smtp)
    assert outcome["accepted"] == ["pm@example.gov", "expert@example.gov"] and list(outcome["refused"]) == ["plain@example.gov"]
    sender, recipients, _ = smtp.outbox[0]
    assert sender == "hello@example.org" and recipients == ["pm@example.gov", "expert@example.gov", "plain@example.gov"] and smtp.logins == ["horus@example.org"]
    assert (smtp.host, smtp.port) == ("smtp.test.invalid", 465)


def test_mail_failures_say_what_to_do():
    _, message = build_message()
    with pytest.raises(NotConfigured) as caught:
        ics.send_email(FakeMail(app_password=""), message, ["pm@example.gov"], smtp_factory=FakeSmtp())
    assert "HORUS_MAIL_APP_PASSWORD" in caught.value.message and "~/Horus/configure" in caught.value.hint
    smtp = FakeSmtp()
    smtp.fail_with = smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    with pytest.raises(CalendarError) as caught:
        ics.send_email(FakeMail(), message, ["pm@example.gov"], smtp_factory=smtp)
    assert caught.value.code == "mail_auth" and "app password" in caught.value.hint

    def unreachable(host, port, timeout=None):
        raise OSError("network is unreachable")

    with pytest.raises(CalendarError) as caught:
        ics.send_email(FakeMail(), message, ["pm@example.gov"], smtp_factory=unreachable)
    assert caught.value.code == "network"



def test_the_smtp_port_decides_tls_from_the_first_byte_or_starttls(monkeypatch):
    """Port 465 is TLS from the first byte; any other port (587 on most providers) is plain at first and upgraded with
    STARTTLS before the password is sent, exactly as horus_mail sends. Found by the E2E run: invitations always
    opened TLS at once, so a mailbox on port 587 could send emails but not invitations."""
    _, message = build_message()
    seen = []

    class Recorder:
        def __init__(self, host, port, timeout=None):
            seen.append((type(self).__name__, host, port))

        def starttls(self, *args, **kwargs):
            seen.append("starttls")

        def login(self, user, password):
            seen.append("login")

        def send_message(self, msg, from_addr=None, to_addrs=None):
            seen.append("send")
            return {}

        def close(self):
            seen.append("close")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class Plain(Recorder):
        pass

    class Implicit(Recorder):
        pass

    monkeypatch.setattr(smtplib, "SMTP", Plain)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Implicit)
    mail = FakeMail()
    mail.smtp_port = 587
    assert ics.send_email(mail, message, ["pm@example.gov"]) == {"accepted": ["pm@example.gov"], "refused": {}}
    assert seen == [("Plain", "smtp.test.invalid", 587), "starttls", "login", "send"]
    seen.clear()
    mail.smtp_port = 465
    ics.send_email(mail, message, ["pm@example.gov"])
    assert seen == [("Implicit", "smtp.test.invalid", 465), "login", "send"]


# ---- wording ---------------------------------------------------------------------------------------------
def arabic(**changes) -> InvitationInput:
    values = dict(language="ar", kind="steering", title="اجتماع اللجنة التوجيهية", start=START, duration_min=90, timezone_name="Africa/Cairo", platform="zoom", join_url=ZOOM_LINK,
                  agenda=("مراجعة التقدم", "اعتماد الخطوات القادمة"), passcode="482913", meeting_number="812 3456 7891", contact_email="hello@example.org")
    values.update(changes)
    return InvitationInput(**values)


def strip_marks(text: str) -> str:
    for mark in (RLM, RLE, PDF, LRM):
        text = text.replace(mark, "")
    return text


def test_arabic_invitation_reads_as_official_correspondence():
    invitation = compose(arabic())
    assert invitation.title == "اجتماع اللجنة التوجيهية" and invitation.subject == "دعوة | اجتماع اللجنة التوجيهية | الأحد 20 ديسمبر 2026"
    text = strip_marks(invitation.plain)
    paragraphs = text.strip().split("\n\n")
    assert paragraphs[0] == "تحية طيبة وبعد،"
    assert paragraphs[1] == "نتشرف بدعوة سيادتكم لحضور اجتماع اللجنة التوجيهية، وذلك يوم الأحد الموافق 20 ديسمبر 2026 في تمام الساعة 10:00 صباحًا بتوقيت القاهرة، ولمدة ساعة ونصف، عبر منصة Zoom."
    assert paragraphs[2] == "ويتضمن جدول الأعمال ما يأتي:\nأولًا: مراجعة التقدم\nثانيًا: اعتماد الخطوات القادمة"
    assert paragraphs[3] == f"رابط الانضمام إلى الاجتماع:\n{ZOOM_LINK}\nرقم الاجتماع: 812 3456 7891، ورمز الدخول: 482913."
    assert paragraphs[4] == "ونحيط سيادتكم علمًا بأن «حورس» (Horus) وكيل ذكاء اصطناعي يشارك في الاجتماع ويتولى إعداد محضره، وسيستأذن السادة الحضور في مستهل الاجتماع قبل تسجيله."
    assert paragraphs[5] == "وللاستفسار أو لاقتراح موعد آخر، يمكن مراسلة فريق العمل على البريد الإلكتروني:\nhello@example.org"
    assert paragraphs[6] == "وتفضلوا بقبول فائق الاحترام والتقدير،\nحورس"
    assert "لا تترددوا" not in text and "MTG-" not in text


def test_latin_words_numbers_and_links_cannot_break_the_right_to_left_text():
    invitation = compose(arabic())
    for line in invitation.plain.splitlines():
        if wording.has_arabic(line):
            assert line.startswith(RLM + RLE) and line.endswith(PDF) and line.count(RLE) == line.count(PDF) == 1
        elif line:
            assert line in (ZOOM_LINK, "hello@example.org")  # links and addresses stand alone, untouched, so they stay clickable
    number_line = next(line for line in invitation.plain.splitlines() if "812" in line and line != ZOOM_LINK)
    assert f"{LRM}812 3456 7891{LRM}" in number_line and f"{LRM}482913{LRM}" in number_line  # the groups of the number keep their order
    html = invitation.html
    assert html.startswith('<div dir="rtl" lang="ar"') and '<span dir="ltr">Zoom</span>' in html and '<span dir="ltr">Horus</span>' in html
    assert '<span dir="ltr">812 3456 7891</span>' in html and f'<a href="{ZOOM_LINK}" dir="ltr"' in html and '<a href="mailto:hello@example.org" dir="ltr"' in html
    assert RLE not in html and LRM not in html


def test_text_from_the_meeting_is_escaped_in_html():
    invitation = compose(arabic(title="مراجعة <RIA> & خطة العمل", agenda=("بند <b>أول</b>",), passcode="9x!k&Q2"))
    assert "&lt;<span dir=\"ltr\">RIA</span>&gt; &amp; خطة العمل" in invitation.html and "&lt;<span dir=\"ltr\">b</span>&gt;" in invitation.html
    assert '<span dir="ltr">9x!k&amp;Q2</span>' in invitation.html and "<b>" not in invitation.html


def test_arabic_indic_digits_when_the_engagement_asks_for_them():
    invitation = compose(arabic(numerals="arab", platform="meet", join_url="https://meet.google.com/abc-defg-hij", passcode=None, meeting_number=None))
    text = strip_marks(invitation.plain)
    assert "يوم الأحد الموافق ٢٠ ديسمبر ٢٠٢٦ في تمام الساعة ١٠:٠٠ صباحًا بتوقيت القاهرة" in text and "https://meet.google.com/abc-defg-hij" in text
    assert invitation.subject.endswith("الأحد ٢٠ ديسمبر ٢٠٢٦")


def test_dates_times_and_lengths_in_words():
    summer = datetime(2026, 7, 20, 7, 0, tzinfo=UTC)
    text = strip_marks(compose(arabic(start=summer, duration_min=120, platform="meet", passcode=None, meeting_number=None)).plain)
    assert "يوم الاثنين الموافق 20 يوليو 2026 في تمام الساعة 10:00 صباحًا بتوقيت القاهرة، ولمدة ساعتين" in text  # summer time: 07:00 UTC is 10:00 in Cairo
    assert [wording.ar_duration(m) for m in (30, 45, 60, 90, 120, 150, 180)] == ["نصف ساعة", "45 دقيقة", "ساعة واحدة", "ساعة ونصف", "ساعتين", "ساعتين ونصف", "3 ساعات"]
    assert [wording.ar_time(datetime(2026, 12, 20, h, 0, tzinfo=CAIRO)) for h in (9, 12, 14, 15, 19)] == ["9:00 صباحًا", "12:00 ظهرًا", "2:00 ظهرًا", "3:00 عصرًا", "7:00 مساءً"]
    assert wording.ar_zone("Asia/Riyadh") == "بتوقيت الرياض" and wording.en_zone("Africa/Cairo") == "Cairo time"
    assert wording.default_title("kickoff", "ar") == "الاجتماع الافتتاحي" and wording.default_title("steering", "en") == "Steering committee meeting"


def test_change_of_time_and_cancellation_have_their_own_wording():
    moved = compose(arabic(change="rescheduled", reason="لتعارض الموعد السابق مع التزام آخر."))
    text = strip_marks(moved.plain)
    assert moved.subject.startswith("تعديل موعد | ") and "نتشرف بالإفادة بتعديل موعد اجتماع اللجنة التوجيهية ليكون يوم الأحد الموافق 20 ديسمبر 2026" in text
    assert "ونعتذر لسيادتكم عن هذا التعديل." in text and "لتعارض الموعد السابق مع التزام آخر." in text and ZOOM_LINK in text
    cancelled = compose(arabic(change="cancelled", join_url=""))
    text = strip_marks(cancelled.plain)
    assert cancelled.subject.startswith("إلغاء موعد | ") and "نحيط سيادتكم علمًا بإلغاء موعد اجتماع اللجنة التوجيهية" in text
    assert "رابط الانضمام" not in text and "جدول الأعمال" not in text and "وتفضلوا بقبول فائق الاحترام والتقدير،" in text


def test_english_invitation():
    invitation = compose(InvitationInput(language="en", kind="kickoff", title="Kick-off meeting", start=START, duration_min=60, timezone_name="Africa/Cairo", platform="meet",
                                         join_url="https://meet.google.com/abc-defg-hij", agenda=("Review the objectives",), contact_email="hello@example.org", signature="Horus, for the Test engagement"))
    assert invitation.subject == "Invitation | Kick-off meeting | Sunday 20 December 2026"
    assert "We are pleased to invite you to the Kick-off meeting on Sunday 20 December 2026 at 10:00 Cairo time, for one hour, on Google Meet." in invitation.plain
    assert "Horus is an AI agent. It takes part in the meeting and prepares the minutes" in invitation.plain and invitation.plain.rstrip().endswith("With kind regards,\nHorus, for the Test engagement")
    assert RLM not in invitation.plain and 'dir="rtl"' not in invitation.html
    moved = compose(InvitationInput(language="en", kind="kickoff", title="Kick-off meeting", start=START, duration_min=60, timezone_name="Africa/Cairo", platform="meet", join_url="https://meet.google.com/abc-defg-hij", change="rescheduled"))
    assert moved.subject.startswith("New time | ") and "Sunday 20 December 2026 at 10:00 Cairo time" in moved.plain


# ---- free times ------------------------------------------------------------------------------------------
def local(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_proposals_follow_the_egyptian_week_and_working_hours():
    earliest = datetime(2026, 12, 16, 6, 0, tzinfo=UTC)  # a Wednesday morning
    found = slots.propose([], duration_min=60, earliest=earliest, latest=earliest + timedelta(days=7), count=5)
    assert [s["start"].isoformat() for s in found] == [
        "2026-12-16T10:00:00+02:00",  # Wednesday
        "2026-12-17T12:00:00+02:00",  # Thursday
        "2026-12-20T14:00:00+02:00",  # Sunday: Friday and Saturday are never proposed
        "2026-12-21T10:00:00+02:00",  # Monday
        "2026-12-22T12:00:00+02:00",  # Tuesday
    ]
    for slot in found:
        assert slot["start"].weekday() not in (4, 5) and time(9, 0) <= slot["start"].time() and slot["end"].time() <= time(17, 0) and slot["timezone"] == "Africa/Cairo"
        assert slot["end"] - slot["start"] == timedelta(hours=1)


def test_proposals_stay_at_the_same_wall_clock_time_across_the_end_of_summer_time():
    earliest = datetime(2026, 10, 28, 5, 0, tzinfo=UTC)  # Wednesday 28 October 2026; Egypt leaves summer time on the night of Thursday 29 October
    found = slots.propose([], duration_min=60, earliest=earliest, latest=earliest + timedelta(days=7), count=4)
    assert [s["start"].isoformat() for s in found] == ["2026-10-28T10:00:00+03:00", "2026-10-29T12:00:00+03:00", "2026-11-01T14:00:00+02:00", "2026-11-02T10:00:00+02:00"]
    assert [s["start"].astimezone(UTC).strftime("%d %H:%M") for s in found] == ["28 07:00", "29 09:00", "01 12:00", "02 08:00"]


def test_proposals_across_the_start_of_summer_time():
    earliest = datetime(2027, 4, 29, 5, 0, tzinfo=UTC)  # Thursday 29 April 2027; summer time starts on Friday 30 April
    found = slots.propose([], duration_min=45, earliest=earliest, latest=earliest + timedelta(days=5), count=2)
    assert [s["start"].isoformat() for s in found] == ["2027-04-29T10:00:00+02:00", "2027-05-02T12:00:00+03:00"]
    assert found[1]["end"].isoformat() == "2027-05-02T12:45:00+03:00"


def test_busy_periods_are_avoided_with_a_margin_and_holidays_can_be_excluded():
    earliest = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)  # Sunday 07:00 Cairo
    busy = [
        (local("2026-12-20T09:30:00+02:00"), local("2026-12-20T11:00:00+02:00")),
        (local("2026-12-20T10:45:00+02:00"), local("2026-12-20T12:00:00+02:00")),  # overlaps the first: merged
        (local("2026-12-20T13:00:00+02:00"), local("2026-12-20T17:00:00+02:00")),
    ]
    found = slots.propose(busy, duration_min=45, earliest=earliest, latest=earliest + timedelta(days=3), count=3, exclude_dates=[date(2026, 12, 21)])
    assert found[0]["start"].isoformat() == "2026-12-22T09:00:00+02:00"  # the gap at midday (12:15 to 12:45 with margins) is too short for 45 minutes; Monday 21st is excluded
    assert all(s["start"].date() != date(2026, 12, 21) for s in found)
    for slot in found:
        for start, end in busy:
            assert slot["end"] <= start - timedelta(minutes=15) or slot["start"] >= end + timedelta(minutes=15)


def test_a_full_day_and_a_short_window_give_fewer_proposals_not_wrong_ones():
    earliest = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)
    everything = [(local("2026-12-20T08:00:00+02:00"), local("2026-12-24T18:00:00+02:00"))]
    assert slots.propose(everything, duration_min=60, earliest=earliest, latest=earliest + timedelta(days=4), count=3) == []
    one_day = slots.propose([], duration_min=120, earliest=earliest, latest=earliest + timedelta(hours=12), count=3)
    assert [s["start"].isoformat() for s in one_day] == ["2026-12-20T10:00:00+02:00", "2026-12-20T12:30:00+02:00", "2026-12-20T15:00:00+02:00"]  # same day, never overlapping, a margin between them


def test_working_hours_and_days_can_be_set_per_call():
    hours = slots.WorkingHours(weekdays=slots.parse_weekdays("mon,wed"), start=slots.parse_hours("11:00-15:00")[0], end=slots.parse_hours("11:00-15:00")[1], timezone_name="Asia/Riyadh")
    earliest = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)
    found = slots.propose([], duration_min=60, earliest=earliest, latest=earliest + timedelta(days=7), hours=hours, count=2, preferred=("09:00",))
    assert [s["start"].isoformat() for s in found] == ["2026-12-21T11:00:00+03:00", "2026-12-23T11:00:00+03:00"]
    for bad in ("9-5", "17:00-09:00", "25:00-26:00"):
        with pytest.raises(CalendarError):
            slots.parse_hours(bad)
    with pytest.raises(CalendarError) as caught:
        slots.parse_weekdays("sun,funday")
    assert "funday" in caught.value.message
    with pytest.raises(CalendarError) as caught:
        slots.zone("Africa/Kairo")
    assert "Africa/Cairo" in caught.value.hint
    assert slots.timezone_data_ok() is None



def test_invitation_email_refuses_a_personal_mailbox():
    """Invitations go out on Horus's behalf without a person's approval, so a personal sending address stops them."""
    import pytest
    from horus_calendar.errors import NotConfigured
    from horus_calendar.ics import send_email
    from horus_mail.client import MailSettings

    settings = MailSettings(user="someone@gmail.com", app_password="x" * 16)
    sent = []

    class _SMTP:  # never reached
        def __init__(self, *a, **k):
            sent.append(a)

    with pytest.raises(NotConfigured) as exc:
        send_email(settings, None, ["guest@example.org"], smtp_factory=_SMTP)
    assert "personal address" in str(exc.value) and not sent
