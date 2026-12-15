"""`horus-voice check` and `horus-voice selftest`.

`check` says, in plain words, what is configured and what is missing for a live meeting. It reads the
settings and looks for a running local service; it calls no paid service.

`selftest` holds one short exchange in the meeting language through the real audio path (voice activity
and turn detection, speech recognition, the fast tier, speech synthesis), without a meeting and without a
meeting bot, and prints how long each part took. A service whose key is missing is replaced by a fake that
says so in the output; a fake's time is never presented as a measurement.

The participant's voice is synthesised once with the configured voice and kept in the voice home folder,
so later runs only spend recognition time and the characters of Horus's own replies (about 150).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import wave
from dataclasses import replace
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from dotenv import dotenv_values

from . import fakes, lines, prompt
from .brief import MeetingBrief, Person, Question
from .config import RECALL_REGIONS, VoiceSettings
from .session import SessionOptions, VoiceSession

Out = Callable[[str], None]

# ---------------------------------------------------------------------- check


def realtime_packages() -> dict[str, Optional[str]]:
    """Installed versions of the packages the audio path needs (None when missing)."""
    found: dict[str, Optional[str]] = {}
    for name in ("pipecat-ai", "aiortc", "onnxruntime", "anthropic"):
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = None
    return found


def meeting_provider(settings: VoiceSettings) -> str:
    """HORUS_MEET_PROVIDER as the meeting tools will read it (process environment first, then the .env file)."""
    value = os.environ.get("HORUS_MEET_PROVIDER")
    if not value and settings.env_file:
        value = (dotenv_values(settings.env_file).get("HORUS_MEET_PROVIDER") or "").strip()
    return (value or "voice").strip().lower()


def service_running(settings: VoiceSettings) -> bool:
    try:
        response = httpx.get(f"{settings.service_url}/health", timeout=1.5)
        return response.status_code == 200 and response.json().get("service") == "horus-voice"
    except (httpx.HTTPError, ValueError):
        return False


def check_report(settings: VoiceSettings) -> tuple[list[str], list[tuple[str, str]]]:
    """Plain-language lines about every part of the voice path, and what is missing for a live meeting."""
    d = settings.describe()
    missing = settings.missing_for_meeting() if settings.service_is_local else []
    gap = settings.missing_voice("ar") if settings.service_is_local else None  # English meetings are the exception
    if gap:
        missing.append(gap)
    by_name = {name: fix for name, fix in missing}

    def state(name: str, label: str) -> str:
        return f"missing: {by_name[name]}" if name in by_name else label

    packages = realtime_packages()
    absent = [name for name, version in packages.items() if version is None]
    provider = meeting_provider(settings)
    rows = [
        ("Settings file", d["env_file"]),
        ("Meeting bot (Recall.ai)", state("RECALL_API_KEY", f"key set; region {settings.recall_region}") if settings.recall_region in RECALL_REGIONS else state("RECALL_REGION", "")),
        ("Bot status updates", "signed webhooks (RECALL_WEBHOOK_SECRET is set)" if settings.recall_webhook_secret else "occasional status reads; add RECALL_WEBHOOK_SECRET once a webhook is set up in the Recall dashboard"),
        ("Fast spoken tier (Claude)", state("ANTHROPIC_API_KEY", f"key set; model {settings.fast_model}, thinking {settings.fast_thinking}")),
        ("Hearing and speaking (ElevenLabs)", state("ELEVENLABS_API_KEY", f"key set; recognition {settings.stt_model}, voice model {settings.tts_model}")),
        ("Arabic voice", state("ELEVENLABS_VOICE_ID_AR", d["ELEVENLABS_VOICE_ID_AR"])),
        ("English voice", d["ELEVENLABS_VOICE_ID_EN"] if settings.voice_for("en") else "not set (needed only for meetings held in English)"),
        ("Public address", state("HORUS_VOICE_PUBLIC_URL", settings.public_url or "")),
        ("Audio network path", f"{len(settings.ice_servers)} ICE server(s) configured" if settings.ice_servers else "public STUN only; if the bot joins but Horus cannot hear, add a TURN server in HORUS_VOICE_ICE_SERVERS"),
        ("Realtime packages", "installed (" + ", ".join(f"{n} {v}" for n, v in packages.items() if v) + ")" if not absent else "missing: " + ", ".join(absent) + " (uv pip install 'pipecat-ai[anthropic]==1.18.0' 'aiortc>=1.17,<2')"),
        ("Voice service", (f"running at {settings.service_url}" if service_running(settings) else f"not running; it starts by itself when a meeting begins ({settings.service_url})") if settings.service_is_local else f"remote at {settings.service_url}; it reports its own settings"),
        ("Meeting path", {"voice": "voice (the default): meetings use this service", "meetstream": "meetstream (the previous path, kept as a fallback): meetings do not use this service until HORUS_MEET_PROVIDER is voice", "mock": "mock (tests only): no real meeting is joined"}.get(provider, f"{provider!r} is not a known path; use voice, meetstream or mock")),
    ]
    if absent:
        missing.append(("realtime packages", "install them into the Horus environment"))
    out = [f"  {label:34} {value}" for label, value in rows]
    return out, missing


def connect_checks(settings: VoiceSettings, *, transport: Optional[httpx.BaseTransport] = None, timeout: float = 15.0,
                   statuses: Optional[dict] = None) -> list[tuple[str, bool, str]]:
    """Free, read-only requests that show whether each key and each voice is accepted: no bot is sent,
    nothing is spoken and nothing is billed. Returns (what, accepted, plain words); no value is ever shown.
    `statuses`, when given, receives each request's HTTP status by `what` (None: the service was not reached)."""
    results: list[tuple[str, bool, str]] = []
    seen = statuses if statuses is not None else {}

    def get(http: httpx.Client, url: str, headers: dict) -> httpx.Response:
        try:
            return http.get(url, headers=headers)
        except httpx.TransportError:  # not reached or too slow, once: ask once more before calling the service unreachable
            return http.get(url, headers=headers)

    def call(http: httpx.Client, what: str, url: str, headers: dict, refused: str) -> Optional[httpx.Response]:
        try:
            response = get(http, url, headers)
        except httpx.HTTPError as exc:
            seen[what] = None
            results.append((what, False, f"could not be reached ({type(exc).__name__}); check the internet connection"))
            return None
        seen[what] = response.status_code
        if response.status_code in (401, 403):
            results.append((what, False, refused))
            return None
        if response.status_code == 400:  # a header the service cannot read: a key pasted with other characters in it
            results.append((what, False, "answered 400: what is set is not a well-formed key; paste the key again"))
            return None
        if response.status_code >= 400:
            results.append((what, False, f"answered {response.status_code}; try again in a minute"))
            return None
        return response

    with httpx.Client(transport=transport, timeout=timeout) as http:
        if settings.recall_api_key and settings.recall_region in RECALL_REGIONS:
            if call(http, "Recall.ai key", f"https://{settings.recall_region}.recall.ai/api/v1/bot/?page_size=1", {"Authorization": settings.recall_api_key},
                    f"refused in region {settings.recall_region}: the key is mistyped, or the account is in another region (the first part of the Recall dashboard's address)"):
                results.append(("Recall.ai key", True, f"accepted in region {settings.recall_region}"))
        if settings.anthropic_api_key:
            headers = {"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"}
            if call(http, "Anthropic key", "https://api.anthropic.com/v1/models?limit=1", headers, "refused: the key is mistyped or was revoked (Claude Console, API keys)"):
                model = call(http, "Fast model", f"https://api.anthropic.com/v1/models/{settings.fast_model}", headers, "refused")
                if model is not None:
                    results.append(("Anthropic key", True, f"accepted; {settings.fast_model} is available"))
        if settings.elevenlabs_api_key:
            headers = {"xi-api-key": settings.elevenlabs_api_key}
            plan = call(http, "ElevenLabs key", "https://api.elevenlabs.io/v1/user/subscription", headers, "refused: the key is mistyped, or it lacks the user-read permission")
            if plan is not None:
                tier = str((plan.json() or {}).get("tier") or "unknown")
                note = "; the free plan cannot use voices from the voice library, so choose a paid plan" if tier == "free" else ""
                results.append(("ElevenLabs key", True, f"accepted; plan {tier}{note}"))
                for language, label in (("ar", "Arabic voice"), ("en", "English voice")):
                    voice = settings.voice_for(language)
                    if not voice:
                        continue
                    try:
                        found = get(http, f"https://api.elevenlabs.io/v1/voices/{voice}", headers)
                    except httpx.HTTPError:
                        results.append((label, False, "could not be checked"))
                        continue
                    if found.status_code == 200:
                        info = found.json() or {}
                        name = str(info.get("name") or "").strip()
                        called = f" ({name})" if name else ""
                        if tier == "free" and str(info.get("category") or "premade") != "premade":
                            results.append((label, False, f"found{called}, but a voice from the voice library needs a paid ElevenLabs plan"))
                        else:
                            results.append((label, True, f"found{called}"))
                    else:
                        results.append((label, False, f"not found for this account ({found.status_code}); add it from the voice library, or choose another"))
    return results


# configure-voice checks each key as soon as it is pasted: service -> (the check's name above, the settings field,
# what every such key starts with, or "" when the service has no fixed start).
KEY_CHECKS = {
    "recall": ("Recall.ai key", "recall_api_key", ""),
    "anthropic": ("Anthropic key", "anthropic_api_key", "sk-ant-"),
    "elevenlabs": ("ElevenLabs key", "elevenlabs_api_key", ""),
}


def verify_key(settings: VoiceSettings, service: str, candidate: str, *, transport: Optional[httpx.BaseTransport] = None) -> tuple[int, str]:
    """One pasted key, checked with its service before configure-voice saves it (the same free, read-only request
    as the connect checks). Returns 0 accepted, 3 refused or not a key at all, 4 not checked (the service could not
    be reached), with plain words. The key itself is never in the words, nor in any error that is caught here."""
    label, field_name, start = KEY_CHECKS[service]
    value = (candidate or "").strip()
    if not value:
        return 3, "nothing was pasted"
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return 3, "that has arrow-key or other key codes in it, so it is not the key"
    if start and not value.startswith(start):
        return 3, f"that is not an {label}: those start with {start} (what was pasted has {len(value)} characters)"
    probe = replace(settings, recall_api_key=None, anthropic_api_key=None, elevenlabs_api_key=None,
                    voice_id_ar=None, voice_id_en=None, voice_id_default=None)
    probe = replace(probe, **{field_name: value})
    statuses: dict = {}
    try:
        checked = connect_checks(probe, transport=transport, statuses=statuses)
    except Exception as exc:  # whatever went wrong, its message is not shown: it could quote the key
        return 4, f"the {label} could not be checked ({type(exc).__name__})"
    status = statuses.get(label)
    mine = [(accepted, words) for what, accepted, words in checked if what == label]
    others = [words for what, accepted, words in checked if what != label and not accepted]
    if (mine and mine[0][0]) or (not mine and status == 200):
        words = mine[0][1] if mine else "accepted"
        return 0, f"{label} {words}" + (f" (but {others[0]})" if others else "")
    words = mine[0][1] if mine else "was not checked"
    if status is None or status == 429 or status >= 500:
        return 4, f"{label} {words}"
    return 3, f"{label} {words} (what was pasted has {len(value)} characters)"


# The Egyptian Arabic voices configure-voice offers, by voice id: the name finds each one in the voice library.
LIBRARY_VOICES = {"ocqVw6LVSdCxCra4XhMH": "Abdullah", "EGYKu1CV0vikeTYK5zoc": "Hazem", "x6fvBLXv9YxzoVJQ0wp6": "Mr. Momen"}


def _said(response: httpx.Response, part: str = "message") -> str:
    """The short reason (or, with part="status", the status word) in an ElevenLabs error, if it gives one."""
    try:
        detail = (response.json() or {}).get("detail")
    except ValueError:
        return ""
    if isinstance(detail, dict):
        detail = detail.get(part) or (detail.get("status") if part == "message" else "") or ""
    elif part != "message":
        return ""
    return str(detail or "")[:160]


def ensure_voice(settings: VoiceSettings, voice_id: str, *, transport: Optional[httpx.BaseTransport] = None, timeout: float = 20.0) -> tuple[int, str, str]:
    """Make the chosen voice usable with the ElevenLabs key. A voice from the voice library must be in the account's
    voices before the API speaks with it: when it is not, it is looked up in the library and added once (the voice
    the operator just chose in configure-voice). Returns 0 ready, 3 not possible, 4 not checked; plain words; and
    the voice id to keep (the library's own id, unless ElevenLabs answers with another)."""
    if not settings.elevenlabs_api_key:
        return 4, "the voice was not checked: there is no ElevenLabs key yet", voice_id
    if any(ord(c) < 32 or ord(c) == 127 for c in settings.elevenlabs_api_key):
        return 3, "the voice was not checked: the ElevenLabs key set now has arrow-key or other key codes in it; paste the key again", voice_id
    base, headers = "https://api.elevenlabs.io", {"xi-api-key": settings.elevenlabs_api_key}
    search = LIBRARY_VOICES.get(voice_id, voice_id)
    try:
        with httpx.Client(transport=transport, timeout=timeout) as http:
            found = http.get(f"{base}/v1/voices/{voice_id}", headers=headers)
            if found.status_code == 200:
                name = str((found.json() or {}).get("name") or "the voice").strip()
                return 0, f"{name} is in your ElevenLabs voices", voice_id
            if found.status_code in (401, 403):
                return 3, "ElevenLabs refused the key, so the voice could not be checked", voice_id
            if found.status_code == 400 and _said(found, "status") != "voice_not_found":
                return 3, "ElevenLabs could not read the key set now (400), so the voice was not checked; paste the key again", voice_id
            if found.status_code not in (400, 404):
                return 4, f"ElevenLabs answered {found.status_code}, so the voice was not checked", voice_id
            listed = http.get(f"{base}/v1/shared-voices", params={"search": search, "page_size": 100}, headers=headers)
            if listed.status_code != 200:
                return 4, f"the voice library answered {listed.status_code}, so the voice was not added", voice_id
            match = next((v for v in (listed.json() or {}).get("voices") or [] if v.get("voice_id") == voice_id), None)
            if not match or not match.get("public_owner_id"):
                return 3, "this voice is neither in your ElevenLabs voices nor in the voice library: check the id, or choose another", voice_id
            name = str(match.get("name") or search).strip()
            added = http.post(f"{base}/v1/voices/add/{match['public_owner_id']}/{voice_id}", headers=headers, json={"new_name": name})
            if added.status_code == 200:
                try:
                    kept = str((added.json() or {}).get("voice_id") or voice_id)
                except ValueError:
                    kept = voice_id
                return 0, f"{name} was added to your ElevenLabs voices from the voice library", kept
            reason = _said(added)
            return 3, (f"ElevenLabs did not add {name} ({added.status_code}{': ' + reason if reason else ''}). Add it yourself in ElevenLabs:"
                       f" Voices, Voice library, search {search}, Add to my voices"), voice_id
    except httpx.HTTPError as exc:
        return 4, f"ElevenLabs could not be reached ({type(exc).__name__}), so the voice was not checked", voice_id


def run_check(settings: VoiceSettings, out: Out = print, connect: bool = False, transport: Optional[httpx.BaseTransport] = None) -> int:
    """0 ready; 2 something is missing; 3 a service refused a key or a voice (only with connect)."""
    rows, missing = check_report(settings)
    out("Horus voice: what is configured")
    out("")
    for row in rows:
        out(row)
    out("")
    refused: list[tuple[str, bool, str]] = []
    if connect and settings.service_is_local:
        checked = connect_checks(settings, transport=transport)
        if checked:
            out("Keys, checked with the services (read-only requests; nothing is billed):")
            for what, accepted, words in checked:
                out(f"  {'ok' if accepted else 'NO':3} {what:16} {words}")
            out("")
        refused = [c for c in checked if not c[1]]
    if missing:
        out("Not ready for a live meeting. Missing:")
        for name, fix in missing:
            out(f"  - {name}: {fix}")
        out("")
        fallback = "Meetings stay on the previous path meanwhile (HORUS_MEET_PROVIDER=meetstream)." if meeting_provider(settings) == "meetstream" else "To hold meetings on the previous path meanwhile, set HORUS_MEET_PROVIDER=meetstream."
        out("Run ~/Horus/configure-voice to fill them in. " + fallback)  # never advise a setting that is already in force
        return 2
    if refused:
        out("Not ready for a live meeting: " + "; ".join(f"{what} {words}" for what, _, words in refused) + ".")
        out("Run ~/Horus/configure-voice again to correct it.")
        return 3
    out("Ready for a live meeting. Try it first with ~/Horus/test-meeting.")
    return 0


# ---------------------------------------------------------------------- the self-test exchange

SAMPLE_LINES = {
    "ar": (
        "أنا شايف إن أكبر مشكلة في التطبيق هي التكلفة على الشركات الصغيرة، خصوصا في الأول.",
        "طيب، هو كام شركة سجلت في المنظومة لحد دلوقتي؟",
    ),
    "en": (
        "I think the biggest problem in implementation is the cost for small firms, especially at the start.",
        "And how many firms have registered in the system so far?",
    ),
}
FAKE_REPLY = {
    "ar": "مفهوم، التكلفة على الشركات الصغيرة في البداية. إيه أكتر بند في التكلفة دي بيضغط عليهم؟",
    "en": "I see, the cost for small firms at the start. Which part of that cost weighs on them most?",
}
FIRST_QUESTION = {
    "ar": "إيه أكبر تحدي بيواجه حضرتك في تطبيق المنظومة الجديدة؟",
    "en": "What is the biggest challenge you face in implementing the new system?",
}


def selftest_brief(language: str = "ar") -> MeetingBrief:
    """A labelled test brief: nothing in it comes from an engagement."""
    ar = language == "ar"
    return MeetingBrief(
        meeting_id="SELFTEST",
        title="Horus voice self-test",
        kind="interview",
        language="ar" if ar else "en",
        spoken_variety="ar-EG" if ar else "en",
        purpose="اختبار تقني قصير لصوت حورس من غير اجتماع" if ar else "a short technical test of the Horus voice, without a meeting",
        questions=[
            Question(id="Q1", text=FIRST_QUESTION["ar" if ar else "en"], priority=1),
            Question(id="Q2", text="مين أكتر جهة متأثرة بالتحدي ده؟" if ar else "Who is most affected by that challenge?", priority=2),
        ],
        disclosure_script=lines.disclosure("ar" if ar else "en", purpose="اختبار تقني لصوت حورس" if ar else "a technical test of the Horus voice"),
        hand_over=["Any number or fact about registrations, firms or the system."],
        participants=[Person(name="مشارك في الاختبار" if ar else "Test participant", role="stakeholder")],
    )


def opening_messages(brief: MeetingBrief) -> list[dict]:
    """The conversation as it stands in a meeting once consent is recorded and the first question asked,
    so that the fast tier is tested in the context it really works in."""
    from .pipeline import BACKSTAGE_OPENING
    from .textguard import backstage

    ar = brief.language == "ar"
    return [
        {"role": "user", "content": backstage(BACKSTAGE_OPENING)},
        {"role": "assistant", "content": brief.disclosure_script},
        {"role": "user", "content": ("أيوه، مفيش مشكلة. اتفضل." if ar else "Yes, that is fine. Go ahead.") + "\n\n" + prompt.note_consent_recorded(brief.mode, "Thank them in a few words if you have not yet, then ask the first planned question.")},
        {"role": "assistant", "content": ("شكرا لحضرتك. " if ar else "Thank you. ") + FIRST_QUESTION["ar" if ar else "en"]},
    ]


async def prime_live(session: VoiceSession) -> None:
    """For the self-test and the tests only: put a session where it stands after the disclosure has been
    spoken and consent recorded, without speaking the disclosure. Not reachable from the control API or the
    meeting tools, which always go through the real disclosure and consent."""
    session.disclosed_at = session.clock()
    session.consent = {"granted": True, "quote": "self-test", "by": None, "t": round(session.clock(), 3), "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "recorded": True}
    session._consent_recorded.set()
    session.state = "live"
    if session.audio is not None:
        session.audio.allow_hearing(True)
        session.audio.allow_replies(True)


def _sample_cache(settings: VoiceSettings, text: str, voice: str) -> Path:
    digest = hashlib.sha1(f"{voice}|{text}".encode("utf-8")).hexdigest()[:12]
    return settings.home / "selftest" / f"sample-{digest}.pcm"


async def participant_audio(settings: VoiceSettings, text: str, language: str, out: Out) -> bytes:
    """16 kHz mono speech of a participant's line, synthesised once and then reused."""
    voice = settings.voice_for(language)
    assert voice and settings.elevenlabs_api_key
    path = _sample_cache(settings, text, voice)
    if path.is_file() and path.stat().st_size > 16000:
        return path.read_bytes()
    out(f"  (synthesising the participant's line once: {len(text)} characters)")
    body: dict[str, Any] = {"text": text, "model_id": "eleven_flash_v2_5"}
    if language == "ar":
        body["language_code"] = "ar"
    async with httpx.AsyncClient(base_url="https://api.elevenlabs.io", headers={"xi-api-key": settings.elevenlabs_api_key}, timeout=60.0) as client:
        response = await client.post(f"/v1/text-to-speech/{voice}", params={"output_format": "pcm_16000"}, json=body)
    if response.status_code != 200:
        raise RuntimeError(f"ElevenLabs refused the sample synthesis (HTTP {response.status_code}): {response.text[:200]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return response.content


async def network_round_trip(url: str) -> Optional[float]:
    """Milliseconds for one HTTPS request to a service's public address (no key, no cost)."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.head(url)
            started = time.monotonic()
            await client.head(url)
            return (time.monotonic() - started) * 1000
    except httpx.HTTPError:
        return None


def _write_wav(path: Path, pcm: bytes, rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm)


def heard_since(transcript: list[dict], start: int) -> Optional[str]:
    """What participants said from transcript entry `start` on, joined: a speaker who pauses mid-sentence reaches
    the transcript in several pieces."""
    parts = [str(t.get("text") or "").strip() for t in transcript[start:] if not t.get("is_bot")]
    return " ".join(p for p in parts if p) or None


async def run_selftest(settings: VoiceSettings, *, language: str = "ar", turns: int = 2, out: Out = print, force_fakes: bool = False) -> dict:
    """The exchange: the participant answers the first question (Horus replies), then asks for a figure
    (Horus acknowledges and hands it over; the test answers as the slow tier would; Horus speaks it).
    Returns the measurements; also written to <voice home>/selftest/last.json."""
    from pipecat.frames.frames import InputAudioRawFrame, TranscriptionFrame

    from . import pipeline as realtime

    realtime.quiet_logs("ERROR")
    lang = "en" if language.lower().startswith("en") else "ar"
    real_hearing = bool(settings.elevenlabs_api_key) and bool(settings.voice_for(lang)) and not force_fakes
    real_voice = real_hearing
    real_model = bool(settings.anthropic_api_key) and not force_fakes
    brief = selftest_brief(lang)
    samples = SAMPLE_LINES[lang][: max(1, min(2, turns))]

    out(f"Horus voice self-test ({'Arabic' if lang == 'ar' else 'English'}, no meeting, no meeting bot)")
    out(f"  speech recognition  {'ElevenLabs ' + settings.stt_model + ' (real)' if real_hearing else 'FAKE: the transcript is given directly (no ELEVENLABS_API_KEY)'}")
    out(f"  fast tier           {settings.fast_model + ' (real)' if real_model else 'FAKE: scripted replies, no model was called (no ANTHROPIC_API_KEY)'}")
    voice_note = "" if settings.voice_id_ar or lang == "en" else ", using ELEVENLABS_VOICE_ID because ELEVENLABS_VOICE_ID_AR is not set"
    out(f"  speech synthesis    {'ElevenLabs ' + settings.tts_model + ' (real' + voice_note + ')' if real_voice else 'FAKE: silence in place of speech'}")
    out(f"  turn detection      {'voice activity + Smart Turn (real, on this machine)' if real_hearing else 'FAKE: end of transcript'}")

    audio: list[bytes] = []
    if real_hearing:
        for text in samples:
            audio.append(await participant_audio(settings, text, lang, out))

    session = VoiceSession(brief, meeting_url="https://selftest.invalid/meeting", public_url="https://selftest.invalid", bot_name=settings.bot_name, bot=fakes.FakeRecall(), options=SessionOptions(auto_disclose=False, delegation_timeout_s=30.0))
    fk = fakes.framework_fakes()
    # The voice streams, so the fake meeting must play it in real time, as a meeting does; otherwise the
    # output runs dry between chunks and every reply looks like several.
    transport_in, transport_out = fk.transports(pace=1.0 if real_voice else 0.1, keep_audio=True)
    script = [fakes.reply(FAKE_REPLY[lang]), fakes.reply(lines.pick("ack", lang, 0), tool=("hand_over", {"question": samples[-1], "reason": "needs_facts"}))]
    model = None if real_model else fakes.FakeAnthropic(script=script, default="")
    tts = None if real_voice else fk.FakeTTS(text_transforms=[("*", realtime.speakable_transform)])
    options = realtime.options_from_settings(settings) if real_hearing else realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.3)
    handle = realtime.build_voice_pipeline(session, settings, transport_in=transport_in, transport_out=transport_out, stt="default" if real_hearing else None, tts=tts, anthropic_client=model, options=options, messages=opening_messages(brief))
    await session.attach_audio(handle)
    started = time.monotonic()
    await handle.start()
    connect_s = time.monotonic() - started
    session.audio_connected = True
    await prime_live(session)
    state = handle._st

    chunk = 640  # 20 ms at 16 kHz
    silence = b"\x00" * chunk
    user_turns = lambda: sum(1 for t in session.transcript if not t.get("is_bot"))  # noqa: E731

    async def push(pcm: bytes) -> None:
        for offset in range(0, len(pcm), chunk):
            await transport_in.push_audio_frame(InputAudioRawFrame(audio=pcm[offset : offset + chunk].ljust(chunk, b"\x00"), sample_rate=16000, num_channels=1))
            await asyncio.sleep(0.02)

    async def speak_participant(i: int) -> None:
        """The participant's line, then silence until the turn has ended. Recognition is billed by the
        second of audio sent, so no audio is sent while Horus answers."""
        if not real_hearing:
            await transport_in.push_frame(TranscriptionFrame(text=samples[i], user_id="participant", timestamp=datetime.now(timezone.utc).isoformat()))
            return
        before = user_turns()
        await push(silence * 25)
        await push(audio[i])
        deadline = time.monotonic() + 6.0
        while user_turns() == before and time.monotonic() < deadline:
            await push(silence * 5)

    async def wait_for(predicate: Callable[[], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() > deadline:
                return False
            await asyncio.sleep(0.05)
        return True

    def quiet() -> bool:
        return not state.bot_speaking and not state.llm_active and state.bot_stops >= state.bot_starts

    results: dict[str, Any] = {"language": lang, "real": {"recognition": real_hearing, "fast_tier": real_model, "voice": real_voice}, "pipeline_start_s": round(connect_s, 2), "turns": []}
    try:
        for i, text in enumerate(samples):
            before = len(session.latency)
            bot_turns = sum(1 for t in session.transcript if t.get("is_bot"))
            heard_from = len(session.transcript)
            out("")
            out(f"Participant: {text}")
            await speak_participant(i)
            replied = await wait_for(lambda: len(session.latency) > before and quiet() and sum(1 for t in session.transcript if t.get("is_bot")) > bot_turns, 30.0)
            heard_text = heard_since(session.transcript, heard_from)
            said = next((t["text"] for t in reversed(session.transcript) if t.get("is_bot")), None)
            sample = session.latency[before].to_dict() if len(session.latency) > before else {}
            turn: dict[str, Any] = {"participant": text, "heard": heard_text, "horus": said, "latency": sample, "replied": replied}
            out(f"Heard:       {heard_text or '(nothing)'}")
            out(f"Horus:       {said or '(no reply within 30 seconds)'}")
            open_now = session.delegations.open()
            if open_now:
                d = open_now[0]
                turn["handed_over"] = d.question
                out(f"Handed over: {d.question}  (the meeting tools would now ask the slow tier)")
                starts = state.bot_starts
                answered_at = time.monotonic()
                speaking = asyncio.ensure_future(session.answer(d.id, lines.line("test_answer", lang)))
                began = await wait_for(lambda: state.bot_starts > starts, 15.0)
                first_audio = (time.monotonic() - answered_at) * 1000 if began else None
                await speaking
                await wait_for(quiet, 15.0)
                turn["answer_first_audio_ms"] = round(first_audio, 1) if first_audio is not None else None
                out(f"Horus:       {lines.line('test_answer', lang)}  (the slow tier's answer, spoken as written)")
            elif i == len(samples) - 1 and len(samples) > 1:
                turn["handed_over"] = None
                out("Handed over: nothing. The fast tier should have handed this question over: it asks for a figure that is not in its brief.")
            results["turns"].append(turn)
    finally:
        await handle.close()

    if model is not None:
        results["model_calls"] = len(model.calls)
        if model.calls:
            first = model.calls[0]
            results["model_request"] = {"thinking": first.get("thinking"), "output_config": first.get("output_config"), "tools": len(first.get("tools") or []), "max_tokens": first.get("max_tokens")}
    reply_audio = bytes(transport_out.audio or b"")
    folder = settings.home / "selftest"
    if reply_audio and real_voice:
        _write_wav(folder / "last-reply.wav", reply_audio, transport_out.sample_rate_seen or options.out_rate)
        results["reply_audio"] = str(folder / "last-reply.wav")
    rtt = {"elevenlabs_ms": await network_round_trip("https://api.elevenlabs.io/") if real_hearing else None, "anthropic_ms": await network_round_trip("https://api.anthropic.com/") if real_model else None}
    results["network_round_trip"] = {k: (round(v, 1) if v is not None else None) for k, v in rtt.items()}
    results["notices"] = [{"code": e.get("code"), "message": e.get("message")} for e in session.events if e.get("kind") == "notice"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "last.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _print_summary(results, out)
    return results


def _ms(value: Optional[float], real: bool) -> str:
    if value is None:
        return "not measured"
    return f"{value / 1000:.2f} s" + ("" if real else "  (includes a FAKE part)")


def _print_summary(results: dict, out: Out) -> None:
    real = results["real"]
    out("")
    out("Delay after the participant stopped speaking (per reply):")
    for n, turn in enumerate(results["turns"], 1):
        lat = turn.get("latency") or {}
        out(f"  reply {n}")
        out(f"    final transcript       {_ms(lat.get('transcript_ms'), real['recognition']) if real['recognition'] else 'FAKE (no recognition ran)'}")
        out(f"    first word written     {_ms(lat.get('first_token_ms'), real['recognition'] and real['fast_tier'])}")
        out(f"    first audio out        {_ms(lat.get('first_audio_ms'), all(real.values()))}")
        if lat.get("llm_ttfb_ms") is not None and real["fast_tier"]:
            out(f"    model, first token     {lat['llm_ttfb_ms'] / 1000:.2f} s after the request")
        if lat.get("tts_ttfb_ms") is not None and real["voice"]:
            out(f"    voice, first audio     {lat['tts_ttfb_ms'] / 1000:.2f} s after the text")
        if turn.get("answer_first_audio_ms") is not None:
            out(f"    slow-tier answer heard {turn['answer_first_audio_ms'] / 1000:.2f} s after it arrived")
    if not real["fast_tier"]:
        out("  The fast tier was a fake, so 'first word' and 'first audio' leave out the model's own time.")
        out("  Add ANTHROPIC_API_KEY (~/Horus/configure-voice) and run this again to measure it.")
    rtt = results.get("network_round_trip") or {}
    if rtt.get("elevenlabs_ms") is not None:
        out(f"Network: one request to ElevenLabs takes {rtt['elevenlabs_ms']:.0f} ms from this machine" + (f", to Anthropic {rtt['anthropic_ms']:.0f} ms." if rtt.get("anthropic_ms") is not None else "."))
    if results.get("reply_audio"):
        out(f"Horus's replies are saved to {results['reply_audio']} so you can listen to the voice.")
    for notice in results.get("notices") or []:
        out(f"Problem reported: {notice['message']}")
