"""The words of an invitation, in formal Modern Standard Arabic (the default) and in English.

The Arabic follows the register of official Egyptian correspondence: «تحية طيبة وبعد،», the request in the
first lines, «سيادتكم» as the pronoun of respect, Egyptian month names, the time with its zone, and the
closing «وتفضلوا بقبول فائق الاحترام والتقدير،». Nothing in it is taken from the internal meeting record
except what the caller passes as title, message and agenda.

Right-to-left safety. An invitation is read in places Horus does not control (a calendar description, the
body Outlook builds from the calendar file), where the paragraph direction may be left to right. So every
Arabic line of the plain text starts with a right-to-left mark and is wrapped in an embedding (RLE … PDF):
the line then orders itself correctly whatever surrounds it. Links and email addresses stand alone on their
own lines with no invisible character near them, so they can be clicked and copied. The HTML version uses
real markup (`dir="rtl"`, with `dir="ltr"` spans for Latin words)."""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Sequence
from zoneinfo import ZoneInfo

RLM, RLE, PDF = "\u200f", "\u202b", "\u202c"  # right-to-left mark; start and end of a right-to-left embedding
LRM = "\u200e"  # left-to-right mark: keeps a code, or a number written in groups, in its own order inside an Arabic line
_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN_RUN = re.compile(r"[A-Za-z][A-Za-z0-9 .\-]*[A-Za-z0-9]|[A-Za-z]")
_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

AR_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
AR_WEEKDAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")  # Monday first, as datetime.weekday()
AR_ORDINALS = ("أولًا", "ثانيًا", "ثالثًا", "رابعًا", "خامسًا", "سادسًا", "سابعًا", "ثامنًا", "تاسعًا", "عاشرًا")
EN_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
EN_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

AR_ZONES = {
    "Africa/Cairo": "بتوقيت القاهرة",
    "Asia/Riyadh": "بتوقيت الرياض",
    "Asia/Dubai": "بتوقيت دبي",
    "Asia/Amman": "بتوقيت عمّان",
    "Europe/London": "بتوقيت لندن",
    "UTC": "بالتوقيت العالمي المنسق",
}
EN_ZONES = {"Africa/Cairo": "Cairo time", "Asia/Riyadh": "Riyadh time", "Asia/Dubai": "Dubai time", "Asia/Amman": "Amman time", "Europe/London": "London time", "UTC": "UTC"}

PLATFORM_NAMES = {"meet": "Google Meet", "zoom": "Zoom"}

# Used only when the caller gives no title in the engagement's language.
AR_KIND_TITLES = {
    "kickoff": "الاجتماع الافتتاحي",
    "pm_checkin": "اجتماع المتابعة الدورية",
    "steering": "اجتماع اللجنة التوجيهية",
    "interview": "لقاء تشاوري",
    "workshop": "ورشة عمل",
    "readout": "اجتماع عرض النتائج",
    "final_presentation": "العرض الختامي",
    "internal": "اجتماع داخلي",
}
EN_KIND_TITLES = {
    "kickoff": "Kick-off meeting",
    "pm_checkin": "Progress meeting",
    "steering": "Steering committee meeting",
    "interview": "Consultation meeting",
    "workshop": "Workshop",
    "readout": "Findings meeting",
    "final_presentation": "Final presentation",
    "internal": "Internal meeting",
}
# A title that begins with one of these already names the occasion, so it follows the verb directly.
_AR_OCCASIONS = ("اجتماع", "الاجتماع", "لقاء", "اللقاء", "ورشة", "الورشة", "العرض", "عرض", "جلسة", "الجلسة", "مائدة", "المائدة", "مقابلة", "المقابلة", "ندوة", "الندوة")


def has_arabic(text: Optional[str]) -> bool:
    return bool(text and _ARABIC.search(text))


def mostly_arabic(text: Optional[str]) -> bool:
    """True when the prose of a text is Arabic (links, addresses and record ids are ignored)."""
    if not text:
        return False
    try:
        from horus_state.language import is_mostly_arabic  # the engagement-wide rule, when present

        return bool(is_mostly_arabic(text))
    except Exception:
        letters = re.findall(r"[A-Za-z؀-ۿ]", re.sub(r"https?://\S+|\S+@\S+", " ", text))
        arabic = sum(1 for ch in letters if _ARABIC.match(ch))
        return bool(letters) and arabic / len(letters) >= 0.5


def default_title(kind: str, language: str) -> str:
    table = AR_KIND_TITLES if language == "ar" else EN_KIND_TITLES
    return table.get(kind) or table["internal"]


@dataclass
class InvitationInput:
    language: str  # "ar" or "en"
    kind: str
    title: str
    start: datetime  # timezone-aware
    duration_min: int
    timezone_name: str
    platform: str  # "meet" or "zoom"
    join_url: str
    message: Optional[str] = None
    agenda: Sequence[str] = field(default_factory=tuple)
    passcode: Optional[str] = None
    meeting_number: Optional[str] = None
    contact_email: Optional[str] = None
    signature: Optional[str] = None
    numerals: str = "latn"
    change: Optional[str] = None  # None (first invitation), "rescheduled", "updated" or "cancelled"
    reason: Optional[str] = None


@dataclass
class Invitation:
    title: str
    subject: str
    plain: str
    html: str


# ---- pieces --------------------------------------------------------------------------------------
def _digits(text: str, numerals: str) -> str:
    return text.translate(_ARABIC_DIGITS) if numerals == "arab" else text


def ar_date(moment: datetime, numerals: str = "latn") -> str:
    return _digits(f"{AR_WEEKDAYS[moment.weekday()]} الموافق {moment.day} {AR_MONTHS[moment.month - 1]} {moment.year}", numerals)


def ar_short_date(moment: datetime, numerals: str = "latn") -> str:
    return _digits(f"{AR_WEEKDAYS[moment.weekday()]} {moment.day} {AR_MONTHS[moment.month - 1]} {moment.year}", numerals)


def ar_time(moment: datetime, numerals: str = "latn") -> str:
    hour = moment.hour
    period = "صباحًا" if hour < 12 else "ظهرًا" if hour < 15 else "عصرًا" if hour < 17 else "مساءً"
    return _digits(f"{hour % 12 or 12}:{moment.minute:02d}", numerals) + f" {period}"


def ar_duration(minutes: int, numerals: str = "latn") -> str:
    hours, rest = divmod(int(minutes), 60)
    if rest in (0, 30) and hours >= 1:
        if hours == 1:
            base = "ساعة واحدة" if rest == 0 else "ساعة"
        elif hours == 2:
            base = "ساعتين"
        elif hours <= 10:
            base = _digits(f"{hours} ساعات", numerals)
        else:
            base = _digits(f"{hours} ساعة", numerals)
        return base + (" ونصف" if rest else "")
    if minutes == 30:
        return "نصف ساعة"
    unit = "دقائق" if 3 <= minutes <= 10 else "دقيقة"
    return _digits(f"{minutes} {unit}", numerals)


def ar_zone(name: str) -> str:
    return AR_ZONES.get(name) or f"بالتوقيت المحلي ({name})"


def en_date(moment: datetime) -> str:
    return f"{EN_WEEKDAYS[moment.weekday()]} {moment.day} {EN_MONTHS[moment.month - 1]} {moment.year}"


def en_time(moment: datetime) -> str:
    return f"{moment.hour:02d}:{moment.minute:02d}"


def en_duration(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    if rest == 0 and hours == 1:
        return "one hour"
    if rest == 0 and hours > 1:
        return f"{hours} hours"
    if rest == 30 and hours == 1:
        return "an hour and a half"
    return f"{minutes} minutes"


def en_zone(name: str) -> str:
    return EN_ZONES.get(name) or f"local time ({name})"


def _ar_occasion(kind: str, title: str) -> str:
    """The phrase after «نتشرف بدعوة سيادتكم»: the verb that suits the kind, then the title, quoted only when it needs a noun before it."""
    verb = "للمشاركة في" if kind in ("interview", "workshop") else "لحضور"
    first = title.split()[0] if title.split() else ""
    if first in _AR_OCCASIONS:
        return f"{verb} {title}"
    noun = "ورشة عمل" if kind == "workshop" else "لقاء" if kind == "interview" else "اجتماع"
    return f"{verb} {noun} بعنوان «{title}»"


def _ar_named(kind: str, title: str) -> str:
    """The title as the object of «موعد»: «موعد اجتماع …» or «موعد اجتماع بعنوان «…»»."""
    first = title.split()[0] if title.split() else ""
    if first in _AR_OCCASIONS:
        return title
    noun = "ورشة عمل" if kind == "workshop" else "لقاء" if kind == "interview" else "اجتماع"
    return f"{noun} بعنوان «{title}»"


def _clean(text: Optional[str]) -> str:
    return re.sub(r"[ \t]+", " ", (text or "").strip())


def _paragraphs(text: Optional[str]) -> list[str]:
    return [_clean(p) for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text or "") if _clean(p)]


# ---- blocks: a neutral structure rendered twice (plain text and HTML) -----------------------------
@dataclass
class _Line:
    text: str
    kind: str = "text"  # "text", "link" (a URL alone on its line) or "address" (an email address alone on its line)


def _ar_blocks(inv: InvitationInput) -> list[list[_Line]]:
    local = inv.start.astimezone(ZoneInfo(inv.timezone_name))
    when = f"يوم {ar_date(local, inv.numerals)} في تمام الساعة {ar_time(local, inv.numerals)} {ar_zone(inv.timezone_name)}"
    platform = PLATFORM_NAMES.get(inv.platform, inv.platform)
    blocks: list[list[_Line]] = [[_Line("تحية طيبة وبعد،")]]
    if inv.change == "cancelled":
        text = f"نحيط سيادتكم علمًا بإلغاء موعد {_ar_named(inv.kind, inv.title)}، وهو {when}."
        blocks.append([_Line(text)])
        if inv.reason:
            blocks.append([_Line(_clean(inv.reason))])
        blocks.append([_Line("ونعتذر لسيادتكم عما قد يترتب على ذلك.")])
    else:
        length = f"ولمدة {ar_duration(inv.duration_min, inv.numerals)}"
        if inv.change == "rescheduled":
            text = f"نتشرف بالإفادة بتعديل موعد {_ar_named(inv.kind, inv.title)} ليكون {when}، {length}، عبر منصة {platform}، ونعتذر لسيادتكم عن هذا التعديل."
        else:
            text = f"نتشرف بدعوة سيادتكم {_ar_occasion(inv.kind, inv.title)}، وذلك {when}، {length}، عبر منصة {platform}."
        blocks.append([_Line(text)])
        if inv.change == "rescheduled" and inv.reason:
            blocks.append([_Line(_clean(inv.reason))])
        for paragraph in _paragraphs(inv.message):
            blocks.append([_Line(paragraph)])
        items = [_clean(item) for item in inv.agenda if _clean(item)]
        if items:
            lines = [_Line("ويتضمن جدول الأعمال ما يأتي:")]
            for index, item in enumerate(items):
                label = AR_ORDINALS[index] if index < len(AR_ORDINALS) else _digits(f"البند {index + 1}", inv.numerals)
                lines.append(_Line(f"{label}: {item}"))
            blocks.append(lines)
        link = [_Line("رابط الانضمام إلى الاجتماع:"), _Line(inv.join_url, "link")]
        if inv.platform == "zoom" and (inv.meeting_number or inv.passcode):
            parts = []
            if inv.meeting_number:
                parts.append(f"رقم الاجتماع: {ltr_token(inv.meeting_number)}")
            if inv.passcode:
                parts.append(f"رمز الدخول: {ltr_token(inv.passcode)}")
            link.append(_Line("، و".join(parts) + "."))
        blocks.append(link)
        blocks.append([_Line("ونحيط سيادتكم علمًا بأن «حورس» (Horus) وكيل ذكاء اصطناعي يشارك في الاجتماع ويتولى إعداد محضره، وسيستأذن السادة الحضور في مستهل الاجتماع قبل تسجيله.")])
    if inv.contact_email:
        ask = "وللاستفسار، يمكن مراسلة فريق العمل على البريد الإلكتروني:" if inv.change == "cancelled" else "وللاستفسار أو لاقتراح موعد آخر، يمكن مراسلة فريق العمل على البريد الإلكتروني:"
        blocks.append([_Line(ask), _Line(inv.contact_email, "address")])
    blocks.append([_Line("وتفضلوا بقبول فائق الاحترام والتقدير،"), _Line(_clean(inv.signature) or "حورس")])
    return blocks


_EN_OCCASIONS = ("meeting", "workshop", "presentation", "session", "interview", "roundtable", "briefing", "call", "consultation", "review", "readout", "kick-off", "kickoff")


def _en_named(kind: str, title: str) -> str:
    """The title inside a sentence: "the Kick-off meeting", or "the meeting "Licensing reform options"" when the title is a subject, not an occasion."""
    words = title.split()
    last = words[-1].lower().strip(".,;:") if words else ""
    if last in _EN_OCCASIONS:
        return title if words[0].lower() in ("the", "a", "an") else f"the {title}"
    noun = "workshop" if kind == "workshop" else "consultation" if kind == "interview" else "meeting"
    return f"the {noun} \u201c{title}\u201d"


def _en_blocks(inv: InvitationInput) -> list[list[_Line]]:
    local = inv.start.astimezone(ZoneInfo(inv.timezone_name))
    when = f"on {en_date(local)} at {en_time(local)} {en_zone(inv.timezone_name)}"
    platform = PLATFORM_NAMES.get(inv.platform, inv.platform)
    named = _en_named(inv.kind, inv.title)
    blocks: list[list[_Line]] = []
    if inv.change == "cancelled":
        blocks.append([_Line(f"We are writing to let you know that {named}, planned {when}, has been cancelled.")])
        if inv.reason:
            blocks.append([_Line(_clean(inv.reason))])
        blocks.append([_Line("We apologise for the change to your diary.")])
    else:
        length = f"for {en_duration(inv.duration_min)}"
        if inv.change == "rescheduled":
            blocks.append([_Line(f"We are writing to let you know that {named} has moved. It will now take place {when}, {length}, on {platform}. We apologise for the change.")])
            if inv.reason:
                blocks.append([_Line(_clean(inv.reason))])
        else:
            blocks.append([_Line(f"We are pleased to invite you to {named} {when}, {length}, on {platform}.")])
        for paragraph in _paragraphs(inv.message):
            blocks.append([_Line(paragraph)])
        items = [_clean(item) for item in inv.agenda if _clean(item)]
        if items:
            blocks.append([_Line("The agenda is as follows:")] + [_Line(f"{index}. {item}") for index, item in enumerate(items, start=1)])
        link = [_Line("Joining link:"), _Line(inv.join_url, "link")]
        if inv.platform == "zoom" and (inv.meeting_number or inv.passcode):
            parts = []
            if inv.meeting_number:
                parts.append(f"Meeting ID: {inv.meeting_number}")
            if inv.passcode:
                parts.append(f"passcode: {inv.passcode}")
            link.append(_Line(", ".join(parts) + "."))
        blocks.append(link)
        blocks.append([_Line("Please note that Horus is an AI agent. It takes part in the meeting and prepares the minutes, and it will ask for everyone's consent at the start before recording.")])
    if inv.contact_email:
        ask = "For any question, please write to the team at:" if inv.change == "cancelled" else "For any question, or to propose another time, please write to the team at:"
        blocks.append([_Line(ask), _Line(inv.contact_email, "address")])
    blocks.append([_Line("With kind regards,"), _Line(_clean(inv.signature) or "Horus")])
    return blocks


# ---- rendering -----------------------------------------------------------------------------------
def rtl_line(text: str) -> str:
    """An Arabic line that keeps its order in any surrounding direction."""
    return f"{RLM}{RLE}{text}{PDF}"


def _plain(blocks: list[list[_Line]], language: str) -> str:
    out: list[str] = []
    for block in blocks:
        for line in block:
            if language == "ar" and line.kind == "text" and has_arabic(line.text):
                out.append(rtl_line(line.text))
            else:
                out.append(line.text)
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def ltr_token(text: str) -> str:
    """A code, or a number written in groups ("812 3456 7891"), kept in its own left-to-right order inside an Arabic line."""
    return f"{LRM}{text}{LRM}"


_LTR_PIECE = re.compile("\u200e([^\u200e\n]+)\u200e|" + _LATIN_RUN.pattern)


def _html_text(text: str, language: str) -> str:
    """Escaped text; in Arabic, every Latin word and every marked code sits in its own left-to-right span."""
    if language != "ar":
        return html_lib.escape(text.replace(LRM, ""), quote=False)
    out: list[str] = []
    last = 0
    for match in _LTR_PIECE.finditer(text):
        out.append(html_lib.escape(text[last:match.start()], quote=False))
        inner = match.group(1) if match.group(1) is not None else match.group(0)
        out.append(f'<span dir="ltr">{html_lib.escape(inner, quote=False)}</span>')
        last = match.end()
    out.append(html_lib.escape(text[last:], quote=False))
    return "".join(out)


def _html(blocks: list[list[_Line]], language: str) -> str:
    rtl = language == "ar"
    style = "font-family:'Segoe UI',Tahoma,Arial,sans-serif;font-size:15px;line-height:1.9;color:#1a1a1a;" + ("direction:rtl;text-align:right;" if rtl else "")
    paragraphs: list[str] = []
    for block in blocks:
        rendered: list[str] = []
        for line in block:
            if line.kind == "link":
                href = html_lib.escape(line.text, quote=True)
                rendered.append(f'<a href="{href}" dir="ltr" style="unicode-bidi:embed">{html_lib.escape(line.text, quote=False)}</a>')
            elif line.kind == "address":
                href = html_lib.escape(line.text, quote=True)
                rendered.append(f'<a href="mailto:{href}" dir="ltr" style="unicode-bidi:embed">{html_lib.escape(line.text, quote=False)}</a>')
            else:
                rendered.append(_html_text(line.text, language))
        attr = ' dir="rtl"' if rtl else ""
        paragraphs.append(f'<p{attr} style="margin:0 0 14px 0">' + "<br>\n".join(rendered) + "</p>")
    direction = ' dir="rtl" lang="ar"' if rtl else ' lang="en"'
    return f'<div{direction} style="{style}">\n' + "\n".join(paragraphs) + "\n</div>\n"


def _subject(inv: InvitationInput) -> str:
    local = inv.start.astimezone(ZoneInfo(inv.timezone_name))
    if inv.language == "ar":
        head = {"cancelled": "إلغاء موعد", "rescheduled": "تعديل موعد"}.get(inv.change or "", "دعوة")
        return f"{head} | {inv.title} | {ar_short_date(local, inv.numerals)}"
    head = {"cancelled": "Cancelled", "rescheduled": "New time"}.get(inv.change or "", "Invitation")
    return f"{head} | {inv.title} | {en_date(local)}"


def compose(inv: InvitationInput) -> Invitation:
    """The invitation for one meeting: calendar title, email subject, plain text and HTML."""
    language = "ar" if inv.language == "ar" else "en"
    inv.language = language
    inv.title = _clean(inv.title) or default_title(inv.kind, language)
    blocks = _ar_blocks(inv) if language == "ar" else _en_blocks(inv)
    return Invitation(title=inv.title, subject=_subject(inv), plain=_plain(blocks, language), html=_html(blocks, language))
