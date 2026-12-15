"""What the intake itself writes to a requester: the acknowledgement, in Arabic (the default) or English.

The acknowledgement is the only client-facing text that code writes; everything after it is written by the Principal.
It has to read as a person's note, so it says three concrete things and nothing else: what arrived and when, what the
requester will receive and by which day, and how to reach the people working on the file. It never prints an email
address: a reply goes to the Horus mailbox the message was sent from. The letter is sent through the same command
the Principal uses (`horus send`), which adds the right-to-left HTML part for Arabic and the blind copy to the operator."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

LANGUAGES = ("ar", "en")
DEFAULT_LANGUAGE = "ar"

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
AR_WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]  # Monday first, as date.weekday()
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
EN_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Where the working week runs Sunday to Thursday (weekend Friday and Saturday). Everywhere else: Monday to Friday.
FRIDAY_SATURDAY_WEEKEND = {"EGY", "SAU", "QAT", "KWT", "BHR", "OMN", "JOR", "IRQ", "LBY", "DZA", "SDN", "SYR", "YEM", "PSE", "ISR", "BGD", "MDV"}

SITE = "horushq.ai"
_OWN_SIGNATURE = {
    "ar": "حورس\nوكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي",
    "en": "Horus\nAI agent for government decision-making",
}


def signature(lang: str) -> str:
    """The signature every Horus email carries (the mail package owns its wording), with the site on the last line
    and no mailbox address: replies go to wherever the message came from."""
    try:
        from horus_mail.compose import signature_block

        block = signature_block(lang, site=SITE)
        if block.strip():
            return block
    except Exception:  # noqa: BLE001
        pass
    return _OWN_SIGNATURE["en" if lang == "en" else "ar"] + "\n" + SITE


def request_language(request: dict) -> str:
    """The language the requester chose on the website: "en" only when they chose English; Arabic otherwise."""
    value = str((request or {}).get("language") or "").strip().lower().replace("_", "-")
    if value in ("en", "eng", "english") or value.startswith("en-"):
        return "en"
    return DEFAULT_LANGUAGE


def language_name(lang: str) -> str:
    return "English" if lang == "en" else "Arabic"


def format_date(day: date, lang: str, *, weekday: bool = True, year: bool = True) -> str:
    """`الأحد 13 ديسمبر 2026` or `Sunday 13 December 2026`. Digits are Western in both languages."""
    if lang == "en":
        text = f"{day.day} {EN_MONTHS[day.month - 1]}" + (f" {day.year}" if year else "")
        return f"{EN_WEEKDAYS[day.weekday()]} {text}" if weekday else text
    text = f"{day.day} {AR_MONTHS[day.month - 1]}" + (f" {day.year}" if year else "")
    return f"{AR_WEEKDAYS[day.weekday()]} {text}" if weekday else text


def next_working_day(day: date, country: Optional[str] = None) -> date:
    """The first working day after `day` in the requester's country (public holidays are not known here)."""
    weekend = (4, 5) if (country or "").upper() in FRIDAY_SATURDAY_WEEKEND else (5, 6)
    nxt = day + timedelta(days=1)
    while nxt.weekday() in weekend:
        nxt += timedelta(days=1)
    return nxt


def local_date(stamp: Optional[str], fallback: date) -> date:
    """The calendar day of an ISO timestamp, on this Mac's clock."""
    if not stamp:
        return fallback
    try:
        parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return fallback
    return parsed.astimezone().date() if parsed.tzinfo else parsed.date()


def requester_name(request: dict) -> str:
    """The name as typed, without the job title people often add after a comma."""
    return re.split(r"[,،]", (request.get("name") or "").strip(), maxsplit=1)[0].strip()


_ARTICLE_WORDS = {
    "ministry", "department", "authority", "agency", "office", "government", "general", "national", "central", "supreme", "council",
    "commission", "cabinet", "presidency", "university", "institute", "fund", "board", "bank", "federal", "royal", "public", "state",
}


def _the(org: str) -> str:
    """English wants "the Ministry of Finance" in running text; a company name takes no article."""
    first = org.split(" ", 1)[0].lower() if org else ""
    return f"the {org}" if first in _ARTICLE_WORDS else org


def _clean(value: Optional[str], limit: int = 160) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())[:limit]


def acknowledgement(request: dict, code: str, *, scope_file: Optional[str] = None, today: Optional[date] = None, country: Optional[str] = None) -> dict:
    """The acknowledgement for a website request: {"language", "subject", "text", "promised_by"}.

    `scope_file` is the name of the document that came with the request, when one did. `country` is the ISO code used
    for the working week. `promised_by` is the day the text commits to; the kick-off prompt repeats it to the Principal."""
    lang = request_language(request)
    today = today or date.today()
    received = local_date(request.get("received_at"), today)
    due = next_working_day(today, country)
    name = requester_name(request)
    org = _clean(request.get("organisation"))
    demo = request.get("kind") == "demo"
    wish = _clean(request.get("preferred_week"), 120) if demo else ""
    doc = _clean(scope_file, 120)
    # the demo form asks only for the contact details (since 15 Dec 2026): the reply promises the call, not a reading
    call_only = demo and not doc and not (request.get("scope_text") or "").strip() and not request.get("attachment")

    if lang == "en":
        greeting = f"Dear {name}," if name else "Good day,"
        attached = f", together with the document you attached ({doc})" if doc else ""
        if call_only:
            subject = f"Your request for a demo of Horus (ref. {code})"
            paragraphs = [
                greeting,
                f"Thank you for your interest in Horus. Your request reached us on {format_date(received, 'en')}, and it is filed under the reference {code}.",
                f"By the end of {format_date(due, 'en', year=False)} we will write to you with two proposed times for a call in which we present Horus "
                "and show a demo of how it works.",
                "There is nothing you need to do until then. To add anything, simply reply to this message.",
            ]
        elif demo:
            subject = f"Your request to see Horus at work (ref. {code})"
            about = f" on a scope from {_the(org)}" if org else ""
            timing = f', keeping to the timing you mentioned ("{wish}")' if wish else ""
            paragraphs = [
                greeting,
                f"Thank you for asking to see Horus at work{about}. Your request reached us on {format_date(received, 'en')}{attached}, and it is filed under the reference {code}.",
                f"We have started reading the scope. By the end of {format_date(due, 'en', year=False)} we will write to you with two possible times for the session{timing}, "
                "and a short note on what it will cover against your scope: the questions Horus would answer, the people and institutions it would consult, "
                "the options it would weigh and the documents it would deliver.",
                "There is nothing you need to do until then. To change anything, or to add a document, simply reply to this message.",
            ]
        else:
            subject = f"We have received your scope of work (ref. {code})"
            source = f" for {_the(org)}" if org else ""
            paragraphs = [
                greeting,
                f"Thank you for sending us the scope of work{source}. It reached us on {format_date(received, 'en')}{attached}, and we have opened a file for it under the reference {code}.",
                f"We have started reading it. By the end of {format_date(due, 'en', year=False)} you will have our first reading of the problem, the questions we need answered "
                "before we begin, and a proposed plan with dates for a kick-off meeting.",
                "There is nothing you need to do until then. If something changes on your side, or you would like to add a document, simply reply to this message "
                "and it will reach the team working on your file.",
            ]
        paragraphs += ["Kind regards,", signature("en")]
    else:
        address = "\n".join(line for line in (f"السادة/ {org}" if org else "", f"عناية: {name}" if name else "") if line)
        attached = f" ومعه المستند المرفق ({doc})" if doc else ""
        source = f" المقدم من {org}" if org else " المقدم منكم"
        if call_only:
            subject = f"طلب العرض التوضيحي لحورس، مرجع {code}"
            paragraphs = [
                address,
                "تحية طيبة وبعد،",
                f"نشكر لسيادتكم اهتمامكم بحورس. نتشرف بإفادتكم بأن طلبكم وصل إلينا يوم {format_date(received, 'ar')}، وقد قيدناه لدينا برقم مرجعي {code}.",
                f"وسنوافي سيادتكم في موعد أقصاه نهاية يوم {format_date(due, 'ar')} بموعدين مقترحين لمكالمة نقدّم فيها حورس، مع عرض توضيحي لطريقة عمله.",
                "ولا يلزم سيادتكم اتخاذ أي إجراء حتى ذلك الحين. وإذا رغبتم في إضافة أي شيء، فيكفي الرد على هذه الرسالة.",
            ]
        elif demo:
            subject = f"طلب العرض التوضيحي لحورس، مرجع {code}"
            timing = f" مع مراعاة ما أشرتم إليه بشأن الموعد المناسب لكم ({wish})" if wish else ""
            paragraphs = [
                address,
                "تحية طيبة وبعد،",
                f"نشكر لسيادتكم اهتمامكم بالاطلاع على عمل حورس عن قرب. نتشرف بإفادتكم بأن طلب العرض التوضيحي{source} وصل إلينا يوم {format_date(received, 'ar')}{attached}، "
                f"وقد قيدناه لدينا برقم مرجعي {code}.",
                f"بدأنا دراسة نطاق العمل المرسل بالفعل، وسنوافي سيادتكم في موعد أقصاه نهاية يوم {format_date(due, 'ar')} بموعدين مقترحين للعرض{timing}، ومعهما مذكرة موجزة "
                "بما سيتناوله العرض في ضوء نطاق العمل: الأسئلة التي سيجيب عنها حورس، والجهات التي سيتشاور معها، والبدائل التي سيقيمها، والمخرجات التي سيقدمها.",
                "ولا يلزم سيادتكم اتخاذ أي إجراء حتى ذلك الحين. وإذا رغبتم في تعديل أي شيء أو في إرسال مستندات أخرى، فيكفي الرد على هذه الرسالة.",
            ]
        else:
            subject = f"وصلنا نطاق العمل المقدم منكم، مرجع {code}"
            paragraphs = [
                address,
                "تحية طيبة وبعد،",
                f"نشكر لسيادتكم ثقتكم. نتشرف بإفادتكم بأن نطاق العمل{source} وصل إلينا يوم {format_date(received, 'ar')}{attached}، وقد قيدناه لدينا برقم مرجعي {code}.",
                f"بدأنا دراسته بالفعل، وسنوافي سيادتكم في موعد أقصاه نهاية يوم {format_date(due, 'ar')} بقراءتنا الأولية للمسألة المطروحة، وبالاستيضاحات التي نحتاج إليها "
                "قبل البدء، وبمقترح لخطة العمل ولموعد اجتماع بدء العمل.",
                "ولا يلزم سيادتكم اتخاذ أي إجراء حتى ذلك الحين. وإذا استجد ما ترون إضافته أو تعديله، أو رغبتم في إرسال مستندات أخرى، فيكفي الرد على هذه الرسالة "
                "لتصل مباشرة إلى فريق العمل المعني بالملف.",
            ]
        paragraphs += ["وتفضلوا بقبول فائق الاحترام والتقدير،", signature("ar")]

    paragraphs = [p for p in paragraphs if p]
    return {
        "language": lang,
        "subject": subject,
        "text": "\n\n".join(paragraphs) + "\n",
        "promised_by": due.isoformat(),
    }
