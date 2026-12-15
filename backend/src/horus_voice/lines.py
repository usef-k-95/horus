"""Every scripted line Horus speaks or posts in a meeting, in one place so it can be reviewed.

Arabic lines are educated Egyptian Arabic (عامية المثقفين): Egyptian function words and rhythm, Modern
Standard vocabulary for technical terms, respectful address (حضرتك، حضراتكم), no slang. They carry no
diacritics and no Latin transliteration, because they are sent to speech as written. Wording avoids
words that read two ways without vowels (for example "بدون" and "هدير") and forms spelled differently for
a man and a woman. Where a line speaks to one person (حضرتك), the voice is given the vowel for that person
(address.mark_address); a line with `_neutral` beside it is spoken instead while that person's gender is
not known, and has no singular address at all. The chat line is written text, so it is formal Modern
Standard Arabic.

English lines are used when the engagement language is English.

Lists hold variants of the same line; `pick` rotates through them so Horus does not repeat itself.
"""

from __future__ import annotations

import re

from typing import Optional

LINES: dict[str, dict[str, object]] = {
    "ar": {
        # ---- disclosure and consent ---------------------------------------------------------
        "disclosure_interview": (
            "أهلا بحضرتك، وشكرا على وقت حضرتك. قبل ما نبدأ، أحب أوضح إني حورس، وكيل ذكاء اصطناعي "
            "ومش إنسان، وبتكلم مع حضرتك ضمن {purpose}. الحوار هيتسجل ويتحول لمحضر مكتوب علشان ننقل كلام "
            "حضرتك بدقة. {attribution} وفي أي لحظة، كلمة واحدة من حضرتك تكفي علشان نوقف التسجيل، أو نشيل "
            "أي كلام من المحضر."
        ),
        "disclosure_interview_neutral": (
            "أهلا وسهلا، ومتشكرين جدا. قبل ما نبدأ، أحب أوضح إني حورس، وكيل ذكاء اصطناعي ومش إنسان، "
            "والحوار ده جزء من {purpose}. الحوار هيتسجل ويتحول لمحضر مكتوب علشان ننقل الكلام بدقة. "
            "{attribution} وفي أي لحظة، كلمة واحدة تكفي علشان نوقف التسجيل، أو نشيل أي كلام من المحضر."
        ),
        "disclosure_meeting": (
            "أهلا بحضراتكم، وشكرا على وقتكم. قبل ما نبدأ، أحب أوضح إني حورس، وكيل ذكاء اصطناعي ومش إنسان، "
            "وهكون مسؤول عن إدارة الاجتماع وعرض {purpose} على حضراتكم. الاجتماع هيتسجل ويتحول لمحضر مكتوب "
            "علشان القرارات والملاحظات تتوثق بدقة. وفي أي لحظة، كلمة واحدة من أي حد من حضراتكم تكفي علشان "
            "نوقف التسجيل، أو نشيل أي كلام من المحضر."
        ),
        "purpose_default": "الدراسة اللي بنشتغل عليها",
        "attribution_background": "وهنستخدم الكلام ده في الدراسة من غير ما ننسبه لحضرتك بالاسم.",
        "attribution_not_for_attribution": "والكلام ده مش هيتنسب لحضرتك ولا لجهة عمل حضرتك.",
        "attribution_on_record": "وكلام حضرتك هيتنسب لحضرتك بالاسم والصفة في الدراسة.",
        "attribution_background_neutral": "وهنستخدم الكلام ده في الدراسة من غير ذكر أي اسم.",
        "attribution_not_for_attribution_neutral": "والكلام ده مش هيتنسب لأي اسم ولا لأي جهة.",
        "attribution_on_record_neutral": "والكلام هيتنسب في الدراسة بالاسم والصفة.",
        "consent_request": "مناسب لحضرتك إننا نسجل الحوار ونكمل على الأساس ده؟",
        "consent_request_neutral": "مناسب إننا نسجل الحوار ونكمل على الأساس ده؟",
        "consent_request_meeting": "مناسب لحضراتكم إننا نسجل الاجتماع ونكمل على الأساس ده؟",
        "consent_reask": "علشان أكون متأكد قبل ما نبدأ: مناسب لحضرتك إننا نكمل والحوار بيتسجل ويتكتب في محضر؟",
        "consent_reask_neutral": "علشان أكون متأكد قبل ما نبدأ: مناسب إننا نكمل والحوار بيتسجل ويتكتب في محضر؟",
        "consent_reask_meeting": "علشان أكون متأكد قبل ما نبدأ: مناسب لحضراتكم إننا نكمل والاجتماع بيتسجل ويتكتب في محضر؟",
        "consent_thanks": "شكرا جزيلا. نبدأ.",
        # ---- who is who: asked when someone's gender or title is not known ----------------------
        "intro_request": "قبل ما نبدأ، ممكن تعريف سريع بالاسم والصفة، علشان المحضر؟",
        "intro_request_meeting": "قبل ما نبدأ، ممكن تعريف سريع بحضراتكم، بالاسم والصفة، علشان المحضر؟",
        # ---- the audio came back after a drop (words said in the gap were lost on both sides) --------
        "audio_back_short": "معلش، الصوت قطع ثواني.",
        "audio_back": "معلش، الصوت قطع ثواني ورجع. نكمل من آخر نقطة.",
        "audio_back_restart": "معلش، الصوت قطع ثواني، فهعيد من الأول.",
        "consent_declined": (
            "مفهوم تماما، وشكرا لحضرتك على التوضيح. هنوقف هنا، والفريق هيتواصل مع حضرتك بأسئلة مكتوبة "
            "أو بمكالمة مع أحد الزملاء. شكرا على وقت حضرتك."
        ),
        "consent_declined_neutral": (
            "مفهوم تماما، وشكرا على التوضيح. هنوقف هنا، والفريق هيبعت الأسئلة مكتوبة، أو يرتب مكالمة مع حد "
            "من الزملاء. متشكرين جدا."
        ),
        "disclosure_chat": (
            "حورس، وكيل ذكاء اصطناعي: يسجل هذا الاجتماع ويحول إلى محضر مكتوب لفريق المشروع. المحضر سري، "
            "ولا تنسب الأقوال إلا بحسب ما يتفق عليه. يمكنكم الاعتراض أو طلب إيقاف التسجيل في أي وقت."
        ),
        # ---- holding the floor while the slow tier works ------------------------------------
        "ack": [
            "ثانية واحدة أراجع النقطة دي.",
            "لحظة واحدة أتأكد من المعلومة دي.",
            "سؤال مهم. خليني أراجع البيانات اللي عندي.",
            "ثانية واحدة أرجع للأرقام علشان تكون الإجابة دقيقة.",
        ],
        "handover_timeout": (
            "النقطة دي محتاجة أراجعها كويس. هرجع بيها قبل ما نخلص الاجتماع، أو نبعتها مكتوبة بعده "
            "على طول."
        ),
        "late_answer_bridge": "بخصوص النقطة اللي وعدت أرجع لها:",
        # ---- when something goes wrong -------------------------------------------------------
        "technical_hold": "معلش، حصل عندي عطل فني بسيط. ثانية واحدة وأرجع.",
        "repeat_request": "معلش، الصوت ماكانش واضح عندي. ممكن نعيد آخر نقطة؟",
        # ---- the record ------------------------------------------------------------------------
        "off_record_start": "تمام، الجزء ده هيفضل خارج المحضر.",
        "off_record_end": "تمام، رجعنا للمحضر.",
        "confirm_back": "علشان أتأكد إني سمعت صح: {value}. كده مظبوط؟",
        # ---- presenting and listening ---------------------------------------------------------
        "present_start": "هشارك مع حضراتكم العرض على الشاشة دلوقتي.",
        "present_questions": "لو فيه أي سؤال أو تعليق، اتفضلوا في أي وقت.",
        "present_stop": "كده خلصنا العرض. نفتح باب الأسئلة والنقاش.",
        "listen_only_notice": "أنا مع حضراتكم مستمع، وبكتب الملاحظات. لو حد من حضراتكم حب يسألني، يناديني باسمي.",
        # ---- closing ---------------------------------------------------------------------------
        "closing_interview": (
            "شكرا جزيلا لحضرتك، الكلام كان مفيد جدا. هنبعت لحضرتك ملخص قصير باللي اتفقنا عليه، "
            "وهنتابع المستندات اللي اتكلمنا عنها. مع السلامة."
        ),
        "closing_interview_neutral": (
            "شكرا جزيلا، الكلام كان مفيد جدا. هنبعت ملخص قصير باللي اتفقنا عليه، وهنتابع المستندات اللي "
            "اتكلمنا عنها. مع السلامة."
        ),
        "closing_meeting": "شكرا لحضراتكم. هنبعت محضر الاجتماع والنقاط المتفق عليها النهارده. مع السلامة.",
        # ---- the founder's live test and the self-test (never used in an engagement) -----------
        "late_joiner": "أهلا بحضرتك. للتوضيح، أنا حورس، وكيل ذكاء اصطناعي ومش إنسان، والاجتماع بيتسجل ويتحول لمحضر مكتوب. مناسب لحضرتك إننا نكمل والاجتماع بيتسجل؟",
        "late_joiner_neutral": "أهلا وسهلا. للتوضيح، أنا حورس، وكيل ذكاء اصطناعي ومش إنسان، والاجتماع بيتسجل ويتحول لمحضر مكتوب. مناسب إننا نكمل والاجتماع بيتسجل؟",
        "test_answer": "ده اختبار تقني، فمفيش عندي أرقام حقيقية عن النقطة دي دلوقتي.",
        "test_closing": "شكرا لحضرتك، كده الاختبار خلص. مع السلامة.",
        "test_closing_neutral": "شكرا جزيلا، كده الاختبار خلص. مع السلامة.",
    },
    "en": {
        "disclosure_interview": (
            "Hello, and thank you for your time. Before we start, I should be clear that I am Horus, an AI agent "
            "and not a person, speaking with you as part of {purpose}. This conversation is recorded and turned "
            "into a written record so that your views are captured accurately. {attribution} If at any point you "
            "would like us to stop recording, or to keep something out of the written record, just say so and we will."
        ),
        "disclosure_meeting": (
            "Hello everyone, and thank you for your time. Before we start, I should be clear that I am Horus, an AI "
            "agent and not a person. I will run this meeting and present {purpose}. The meeting is recorded and "
            "turned into a written record so that decisions and comments are captured accurately. If at any point "
            "any of you would like us to stop recording, or to keep something out of the written record, just say so "
            "and we will."
        ),
        "purpose_default": "the study we are working on",
        "attribution_background": "What you say will be used in the study without being attributed to you by name.",
        "attribution_not_for_attribution": "What you say will not be attributed to you or to your organisation.",
        "attribution_on_record": "Your comments will be attributed to you by name and title in the study.",
        "consent_request": "May we record this conversation and continue on that basis?",
        "consent_request_meeting": "May we record this meeting and continue on that basis?",
        "consent_reask": "Just to be sure before we start: are you comfortable continuing with this conversation recorded and written up?",
        "consent_reask_meeting": "Just to be sure before we start: are you all comfortable continuing with this meeting recorded and written up?",
        "consent_thanks": "Thank you. Let us begin.",
        "intro_request": "Before we start, could we have a quick introduction, your name and position, for the record?",
        "intro_request_meeting": "Before we start, could we have a quick round of introductions, names and positions, for the record?",
        # ---- the audio came back after a drop -------------------------------------------------------
        "audio_back_short": "Sorry, the audio dropped for a few seconds.",
        "audio_back": "Sorry, the audio dropped for a few seconds and is back. Let us pick up from where we were.",
        "audio_back_restart": "Sorry, the audio dropped for a few seconds, so I will start again.",
        "consent_declined": (
            "Understood, and thank you for telling me. I will stop here, and the team will follow up with written "
            "questions or a call with a colleague. Thank you for your time."
        ),
        "disclosure_chat": (
            "Horus, an AI agent: this meeting is recorded and turned into a written record for the project team. "
            "The record is confidential and comments are attributed only as agreed. You may object, or ask to "
            "stop the recording, at any time."
        ),
        "ack": [
            "One moment while I check that point.",
            "Give me a second to confirm that.",
            "Good question. Let me check the data I have.",
            "One moment, I want to give you the exact figure.",
        ],
        "handover_timeout": (
            "That point needs a closer look than I can give it right now. I will come back to you on it before "
            "we finish, or in writing straight after the meeting."
        ),
        "late_answer_bridge": "On the point I promised to come back to:",
        "technical_hold": "Apologies, I had a brief technical problem. One moment and I will be with you.",
        "repeat_request": "Apologies, the audio was not clear on my side. Could we repeat the last point?",
        "off_record_start": "Understood, this part stays off the record.",
        "off_record_end": "Thank you, we are back on the record.",
        "confirm_back": "To be sure I heard that correctly: {value}. Is that right?",
        "present_start": "I will share the presentation on screen now.",
        "present_questions": "Please come in with any question or comment at any time.",
        "present_stop": "That completes the presentation. Let us open the floor for questions and discussion.",
        "listen_only_notice": "I am listening and taking notes. If any of you would like to ask me something, call me by name.",
        "closing_interview": (
            "Thank you very much, that was very helpful. I will send you a short summary of what we agreed, and "
            "we will follow up on the documents we discussed. Goodbye."
        ),
        "closing_meeting": "Thank you all. I will send the minutes and the agreed points today. Goodbye.",
        "late_joiner": "Welcome. For clarity, I am Horus, an AI agent and not a person, and this meeting is recorded and turned into a written record. May we continue with it recorded?",
        "test_answer": "This is a technical test, so I have no real figures on that point at the moment.",
        "test_closing": "Thank you, that completes the test. Goodbye.",
    },
}

ATTRIBUTION_RULES = ("background", "not_for_attribution", "on_record")


def lang_key(language: Optional[str]) -> str:
    return "en" if str(language or "ar").strip().lower().startswith("en") else "ar"


_LEADING_THANKS = re.compile(r"^\s*(?:شكر|متشكر|ألف شكر|thank)[^،,.!؟?]*[،,.!؟?]\s*", re.IGNORECASE)
THANKS = re.compile(r"شكر|متشكر|thank", re.IGNORECASE)


def without_thanks(text: str) -> str:
    """A closing line without its opening thanks, for when Horus has just thanked the room: «شكرا جزيلا لحضرتك، الكلام
    كان مفيد جدا. …» becomes «الكلام كان مفيد جدا. …». A line that is nothing but thanks stays as it is."""
    rest = _LEADING_THANKS.sub("", text or "", count=1)
    if rest == text or not rest.strip():
        return text
    return rest[:1].upper() + rest[1:]


def line(key: str, language: Optional[str] = "ar", **values: str) -> str:
    """One scripted line. A list entry returns its first variant; use `pick` to rotate."""
    entry = LINES[lang_key(language)][key]
    text = entry[0] if isinstance(entry, list) else entry
    return str(text).format(**values) if values else str(text)


def pick(key: str, language: Optional[str], n: int) -> str:
    """Variant n (wrapping) of a line that has variants."""
    entry = LINES[lang_key(language)][key]
    if isinstance(entry, list):
        return str(entry[n % len(entry)])
    return str(entry)


def for_person(key: str, language: Optional[str], known: bool) -> str:
    """The line spoken to one person: its `_neutral` variant while their gender is not known, if it has one."""
    lang = lang_key(language)
    if not known and f"{key}_neutral" in LINES[lang]:
        return line(f"{key}_neutral", lang)
    return line(key, lang)


def disclosure(language: Optional[str] = "ar", *, purpose: Optional[str] = None, attribution_rule: str = "background", group: bool = False, with_consent_request: bool = True, neutral: bool = False) -> str:
    """The standard spoken disclosure for a one-to-one interview or, with `group`, for a meeting that
    Horus leads. It ends with the consent request unless told otherwise. `neutral`: the one-to-one
    disclosure with no singular address, for when the person's gender is not known."""
    lang = lang_key(language)
    purpose_text = (purpose or "").strip().rstrip(".") or line("purpose_default", lang)
    if group:
        body = line("disclosure_meeting", lang, purpose=purpose_text)
        ask = line("consent_request_meeting", lang)
    else:
        rule = attribution_rule if attribution_rule in ATTRIBUTION_RULES else "background"
        known = not neutral
        body = for_person("disclosure_interview", lang, known).format(purpose=purpose_text, attribution=for_person(f"attribution_{rule}", lang, known))
        ask = for_person("consent_request", lang, known)
    return f"{body} {ask}" if with_consent_request else body


def all_spoken(language: Optional[str] = None) -> list[tuple[str, str, str]]:
    """(language, key, text) for every line that is sent to speech. Used by the review test."""
    out = []
    for lang, table in LINES.items():
        if language and lang != lang_key(language):
            continue
        for key, entry in table.items():
            if key == "disclosure_chat":
                continue
            for text in entry if isinstance(entry, list) else [entry]:
                out.append((lang, key, str(text)))
    return out
