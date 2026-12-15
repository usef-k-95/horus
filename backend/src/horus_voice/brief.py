"""The meeting brief: everything the fast tier is allowed to know.

It is composed on the engagement side from the approved meeting plan in state (purpose, agenda,
question list, disclosure and consent script, sensitivities) plus what the slow tier adds (facts it may
state, topics it must hand over). The fast tier's instructions are built from it and from nothing else,
which is what keeps a model with no time to think from inventing facts.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional

from . import lines

MODES = ("interview", "present", "listen")
STANDARD_SCRIPT_IDS = ("horus.disclosure.interview", "horus.disclosure.meeting")
GROUP_KINDS = ("kickoff", "pm_checkin", "steering", "workshop", "readout", "final_presentation", "internal")


class BriefError(ValueError):
    """The brief cannot be used for a live meeting. The message says what to fix."""


@dataclass
class Question:
    id: str
    text: str
    priority: int = 2
    purpose: Optional[str] = None
    follow_ups: list[str] = field(default_factory=list)
    asked: bool = False


@dataclass
class AgendaEntry:
    id: str
    item: str
    minutes: Optional[int] = None
    lead: Optional[str] = None


@dataclass
class Fact:
    id: str
    text: str
    source: Optional[str] = None


@dataclass
class Person:
    name: str
    title: Optional[str] = None
    role: str = "stakeholder"
    address: Optional[str] = None  # how Horus addresses this person, for example "معالي الوزير"
    stakeholder: Optional[str] = None
    gender: Optional[str] = None  # "male" or "female" as a source states it (the plan, a biography); None when none does


@dataclass
class MeetingBrief:
    meeting_id: str
    title: str = ""
    kind: str = "interview"
    language: str = "ar"
    spoken_variety: str = "ar-EG"
    numerals: str = "latn"
    purpose: str = ""
    objectives: list[str] = field(default_factory=list)
    decisions_sought: list[str] = field(default_factory=list)
    agenda: list[AgendaEntry] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    follow_up_rules: list[str] = field(default_factory=list)
    disclosure_script: str = ""
    disclosure_script_id: Optional[str] = None
    # The standard one-to-one disclosure with no singular address, spoken when the person's gender is not known yet.
    disclosure_script_neutral: str = ""
    disclosure_chat: Optional[str] = None
    consent_terms: Optional[str] = None
    attribution_rule: str = "background"
    facts: list[Fact] = field(default_factory=list)
    hand_over: list[str] = field(default_factory=list)
    do_not_say: list[str] = field(default_factory=list)
    sensitivities: list[str] = field(default_factory=list)
    participants: list[Person] = field(default_factory=list)
    time_budget_min: Optional[int] = None
    mode: str = "interview"
    group: bool = False
    organisation: Optional[str] = None
    closing_line: Optional[str] = None
    notes: Optional[str] = None

    # ------------------------------------------------------------------ checks
    def validate(self) -> "MeetingBrief":
        """Mirrors integrity rule 21 on the voice side: no session without a purpose and a disclosure
        script that can actually be spoken."""
        if not (self.meeting_id or "").strip():
            raise BriefError("the brief has no meeting id")
        if not (self.disclosure_script or "").strip():
            raise BriefError(
                "the meeting plan has no disclosure script. Add plan.disclosure_script (the words Horus says "
                "to disclose that it is an AI and that the meeting is recorded) before joining"
            )
        if len(self.disclosure_script.strip()) < 40:
            raise BriefError("the disclosure script is too short to be a real disclosure; write the full script in the plan")
        if not (self.purpose or "").strip():
            raise BriefError("the meeting has no purpose; the fast tier cannot explain why it is there")
        if self.mode not in MODES:
            raise BriefError(f"mode must be one of {', '.join(MODES)} (got {self.mode!r})")
        if self.language not in ("ar", "en"):
            raise BriefError(f"language must be ar or en (got {self.language!r})")
        return self

    # ------------------------------------------------------------------ wire format
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "MeetingBrief":
        data = dict(data or {})
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        kwargs = {k: v for k, v in data.items() if k in known}
        kwargs["agenda"] = [AgendaEntry(**_only(AgendaEntry, a)) for a in data.get("agenda") or []]
        kwargs["questions"] = [Question(**_only(Question, q)) for q in data.get("questions") or []]
        kwargs["facts"] = [Fact(**_only(Fact, f)) for f in data.get("facts") or []]
        kwargs["participants"] = [Person(**_only(Person, p)) for p in data.get("participants") or []]
        return cls(**kwargs)

    # ------------------------------------------------------------------ from the engagement state
    @classmethod
    def from_meeting(cls, meeting: dict, language: Optional[dict] = None, extra: Optional[dict] = None, stakeholders: Optional[dict] = None, organisation: Optional[str] = None) -> "MeetingBrief":
        """Build the brief from a `meetings` record as stored in state.

        `language` is the engagement language block ({"primary", "spoken_variety", "numerals"}).
        `extra` is the optional voice brief the slow tier wrote for this meeting (facts, hand_over,
        mode, language, disclosure_chat, closing_line, notes, participants' forms of address).
        `stakeholders` maps stakeholder ids to their records, for names and titles."""
        extra = dict(extra or {})
        language = dict(language or {})
        stakeholders = stakeholders or {}
        plan = meeting.get("plan") or {}
        kind = str(meeting.get("kind") or "interview")
        primary = str(extra.get("language") or language.get("primary") or "ar")
        primary = "en" if primary.lower().startswith("en") else "ar"
        addresses = extra.get("address") or {}

        people: list[Person] = []
        for p in meeting.get("participants") or []:
            if (p.get("role") or "stakeholder") == "horus":
                continue
            record = stakeholders.get(p.get("stakeholder") or "") or {}
            name = p.get("name") or record.get("name")
            if not name:
                continue
            # The slow tier's brief first, then the meeting's participant entry, then the stakeholder record. The brief
            # gives either the form of address alone or {"address", "gender"}.
            given = addresses.get(p.get("stakeholder") or "") or addresses.get(name)
            form, gender = (given.get("address") or given.get("form"), given.get("gender")) if isinstance(given, dict) else (given, None)
            people.append(Person(
                name=name,
                title=record.get("title"),
                role=p.get("role") or "stakeholder",
                address=form or p.get("form_of_address") or record.get("form_of_address"),
                stakeholder=p.get("stakeholder"),
                gender=_gender(gender) or _gender(p.get("gender")) or _gender(record.get("gender")),
            ))
        outsiders = [p for p in people if p.role not in ("supervisor", "observer")]
        group = bool(extra.get("group")) if "group" in extra else (kind in GROUP_KINDS or len(outsiders) > 1)

        purpose = str(meeting.get("purpose") or "").strip()
        script = str(plan.get("disclosure_script") or "").strip()
        script_id = plan.get("disclosure_script_id")
        neutral = ""
        if not script and script_id in STANDARD_SCRIPT_IDS:
            rule = str(plan.get("attribution_rule") or "background")
            script = lines.disclosure(primary, purpose=extra.get("purpose_spoken"), attribution_rule=rule, group=script_id.endswith("meeting"))
            if not script_id.endswith("meeting"):
                neutral = lines.disclosure(primary, purpose=extra.get("purpose_spoken"), attribution_rule=rule, neutral=True)

        questions = [
            Question(id=str(q.get("id") or f"Q{i + 1}"), text=str(q.get("question") or ""), priority=int(q.get("priority") or 2), purpose=q.get("purpose"), follow_ups=list(q.get("follow_up_heuristics") or []), asked=bool(q.get("asked")))
            for i, q in enumerate(plan.get("question_guide") or [])
            if q.get("question")
        ]
        agenda = [AgendaEntry(id=f"A{i + 1}", item=str(a.get("item") or ""), minutes=a.get("minutes"), lead=a.get("lead")) for i, a in enumerate(meeting.get("agenda") or []) if a.get("item")]
        facts = [Fact(id=str(f.get("id") or f"F{i + 1}"), text=str(f.get("text") or ""), source=f.get("source")) for i, f in enumerate(extra.get("facts") or []) if f.get("text")]
        mode = str(extra.get("mode") or ("interview" if kind == "interview" else "present" if kind in ("readout", "final_presentation", "steering", "kickoff") else "interview"))
        objectives = list(dict.fromkeys([*(meeting.get("objectives") or []), *(plan.get("objectives") or [])]))
        return cls(
            meeting_id=str(meeting.get("id") or ""),
            title=str(meeting.get("title") or ""),
            kind=kind,
            language=primary,
            spoken_variety=str(language.get("spoken_variety") or ("en" if primary == "en" else "ar-EG")),
            numerals=str(language.get("numerals") or "latn"),
            purpose=purpose,
            objectives=objectives,
            decisions_sought=[str(d.get("statement")) for d in meeting.get("decisions_sought") or [] if d.get("statement")],
            agenda=agenda,
            questions=questions,
            follow_up_rules=list(plan.get("follow_up_rules") or []),
            disclosure_script=script,
            disclosure_script_id=script_id,
            disclosure_script_neutral=neutral,
            disclosure_chat=extra.get("disclosure_chat"),
            consent_terms=plan.get("consent_terms"),
            attribution_rule=str(plan.get("attribution_rule") or "background"),
            facts=facts,
            hand_over=list(dict.fromkeys([*(plan.get("escalation_rules") or []), *(extra.get("hand_over") or [])])),
            do_not_say=list(plan.get("do_not_say") or []),
            sensitivities=list(plan.get("sensitivities") or []),
            participants=people,
            time_budget_min=plan.get("time_budget_min") or meeting.get("time_budget_min"),
            mode=mode,
            group=group,
            organisation=organisation,
            closing_line=extra.get("closing_line"),
            notes=extra.get("notes"),
        )


def _gender(value: Any) -> Optional[str]:
    v = str(value or "").strip().lower()
    return v if v in ("male", "female") else None


def _only(cls: Any, data: dict) -> dict:
    return {k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__}
