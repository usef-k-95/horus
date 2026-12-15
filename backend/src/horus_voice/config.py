"""Settings for the voice runtime. Values come from the process environment first, then from the
backend .env file. Nothing here prints or logs a value: `describe()` reports names and whether each
is set."""

from __future__ import annotations

import json
import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import dotenv_values

RECALL_REGIONS = ("us-west-2", "us-east-1", "eu-central-1", "ap-northeast-1")
DEFAULT_PORT = 8765
DEFAULT_FAST_MODEL = "claude-haiku-5-5"
DEFAULT_TTS_MODEL = "eleven_v4_turbo"
# The public STUN server Recall.ai's own Pipecat demo uses. Without one, the answer to the bot's audio offer
# names only this machine's local network addresses, which the bot cannot reach (pipecat 1.x sets none).
DEFAULT_STUN = "stun:stun.l.google.com:19302"
DEFAULT_STT_MODEL = "scribe_v3_live"
DEFAULT_BOT_NAME = "Horus AI (recording)"
# Where the meeting bot's voice runs: "page", Horus's own page inside the bot (its camera tile), or "recall",
# Recall.ai's own voice client, which hung up by itself again and again in the live tests of 15 Dec 2026.
VOICE_TRANSPORTS = ("page", "recall")


def voice_transport(value: Optional[str]) -> str:
    word = (value or "").strip().lower()
    return "recall" if word in ("recall", "pipecat", "native") else "page"


def find_env_file(start: Optional[Path] = None) -> Optional[Path]:
    """HORUS_ENV_FILE, then the nearest .env above the working folder, then the backend's own."""
    explicit = os.environ.get("HORUS_ENV_FILE")
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    here = (start or Path.cwd()).resolve()
    for folder in [here, *here.parents]:
        candidate = folder / ".env"
        if candidate.is_file():
            return candidate
    packaged = Path(__file__).resolve().parents[2] / ".env"  # backend/.env in a source checkout
    return packaged if packaged.is_file() else None


def default_home() -> Path:
    explicit = os.environ.get("HORUS_VOICE_HOME")
    if explicit:
        return Path(explicit).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "horus" / "voice"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "horus" / "voice"


def _count(value: Optional[str], default: int) -> int:
    try:
        return min(8, max(1, int(value))) if value else default
    except ValueError:
        return default


def _seconds(value: Optional[str], default: float) -> float:
    """A duration setting in seconds, kept within what makes sense for turn-taking (0.3 to 3 s)."""
    try:
        return min(3.0, max(0.3, float(value))) if value else default
    except ValueError:
        return default


def _clean_url(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip().rstrip("/")
    return value or None


@dataclass
class VoiceSettings:
    recall_api_key: Optional[str] = None
    recall_region: str = "us-west-2"
    recall_webhook_secret: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    fast_model: str = DEFAULT_FAST_MODEL
    fast_thinking: str = "off"  # off | adaptive
    elevenlabs_api_key: Optional[str] = None
    voice_id_ar: Optional[str] = None
    voice_id_en: Optional[str] = None
    voice_id_default: Optional[str] = None  # the older single ELEVENLABS_VOICE_ID, used when a language has none
    tts_model: str = DEFAULT_TTS_MODEL
    stt_model: str = DEFAULT_STT_MODEL
    public_url: Optional[str] = None
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    service_url: Optional[str] = None
    control_token: Optional[str] = None
    ice_servers: list = field(default_factory=list)
    max_meetings: int = 1  # meetings this service holds at once (see live-meetings.md: one at a time on the Mac)
    turn_mode: str = "smart"  # smart | silence (see pipeline.PipelineOptions)
    turn_min_silence_s: float = 0.7
    turn_max_silence_s: float = 1.2
    bot_name: str = DEFAULT_BOT_NAME
    voice_transport: str = "page"  # see VOICE_TRANSPORTS
    home: Path = field(default_factory=default_home)
    env_file: Optional[Path] = field(default=None, repr=False)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, env_path: Optional[Path] = None, environ: Optional[dict] = None) -> "VoiceSettings":
        env_file = env_path or find_env_file()
        values: dict[str, str] = {}
        if env_file:
            values.update({k: v for k, v in dotenv_values(env_file).items() if v is not None})
        values.update(os.environ if environ is None else environ)

        def get(name: str, default: Optional[str] = None) -> Optional[str]:
            value = (values.get(name) or "").strip()
            return value or default

        port = int(get("HORUS_VOICE_PORT") or get("HORUS_MEET_LOCAL_PORT") or DEFAULT_PORT)
        home = Path(get("HORUS_VOICE_HOME")).expanduser() if get("HORUS_VOICE_HOME") else default_home()
        return cls(
            recall_api_key=get("RECALL_API_KEY"),
            recall_region=get("RECALL_REGION", "us-west-2"),
            recall_webhook_secret=get("RECALL_WEBHOOK_SECRET"),
            anthropic_api_key=get("ANTHROPIC_API_KEY"),
            fast_model=get("HORUS_VOICE_FAST_MODEL", DEFAULT_FAST_MODEL),
            fast_thinking=(get("HORUS_VOICE_FAST_THINKING", "off") or "off").lower(),
            elevenlabs_api_key=get("ELEVENLABS_API_KEY"),
            voice_id_ar=get("ELEVENLABS_VOICE_ID_AR"),
            voice_id_en=get("ELEVENLABS_VOICE_ID_EN"),
            voice_id_default=get("ELEVENLABS_VOICE_ID"),
            tts_model=get("HORUS_VOICE_TTS_MODEL", DEFAULT_TTS_MODEL),
            stt_model=get("HORUS_VOICE_STT_MODEL", DEFAULT_STT_MODEL),
            public_url=_clean_url(get("HORUS_VOICE_PUBLIC_URL") or get("HORUS_MEET_PUBLIC_URL")),
            host=get("HORUS_VOICE_HOST", "127.0.0.1"),
            port=port,
            service_url=_clean_url(get("HORUS_VOICE_URL")) or f"http://127.0.0.1:{port}",
            control_token=get("HORUS_VOICE_CONTROL_TOKEN"),
            ice_servers=parse_ice_servers(get("HORUS_VOICE_ICE_SERVERS")),
            max_meetings=_count(get("HORUS_VOICE_MAX_MEETINGS"), 1),
            turn_mode=(get("HORUS_VOICE_TURN", "smart") or "smart").lower() if (get("HORUS_VOICE_TURN", "smart") or "smart").lower() in ("smart", "silence") else "smart",
            turn_min_silence_s=_seconds(get("HORUS_VOICE_TURN_MIN_SILENCE_S"), 0.7),
            turn_max_silence_s=_seconds(get("HORUS_VOICE_TURN_MAX_SILENCE_S"), 1.2),
            bot_name=get("HORUS_BOT_NAME", DEFAULT_BOT_NAME),
            voice_transport=voice_transport(get("HORUS_VOICE_TRANSPORT")),
            home=home,
            env_file=env_file,
        )

    # ------------------------------------------------------------------ derived
    @property
    def recall_base_url(self) -> str:
        return f"https://{self.recall_region}.recall.ai"

    @property
    def service_is_local(self) -> bool:
        host = (self.service_url or "").split("://", 1)[-1].split("/", 1)[0].rsplit(":", 1)[0].strip("[]")
        return host in ("127.0.0.1", "localhost", "::1")

    def voice_for(self, language: str) -> Optional[str]:
        """The voice for a language; the older single voice stands in when the language has none."""
        chosen = self.voice_id_en if (language or "ar").lower().startswith("en") else self.voice_id_ar
        return chosen or self.voice_id_default

    def webrtc_ice_servers(self) -> list:
        """The ICE servers for the bot's audio connection: those configured, with the public STUN server
        added unless they name one of their own (the WebRTC library uses one STUN and one TURN server)."""
        servers = [dict(s) for s in self.ice_servers]

        def urls(server: dict) -> list:
            value = server.get("urls")
            return [str(u) for u in (value if isinstance(value, list) else [value])]

        if not any(u.startswith(("stun:", "stuns:")) for server in servers for u in urls(server)):
            servers.insert(0, {"urls": DEFAULT_STUN})
        return servers

    def token_file(self) -> Path:
        return self.home / "control-token"

    def resolve_control_token(self, create: bool = False) -> Optional[str]:
        """The shared secret of the control API. A value in the settings wins. Otherwise a local
        service writes one to a private file that the local horus-meet server reads."""
        if self.control_token:
            return self.control_token
        path = self.token_file()
        if path.is_file():
            token = path.read_text(encoding="utf-8").strip()
            if token:
                return token
        if not create:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(32)
        path.write_text(token, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return token

    # ------------------------------------------------------------------ what is missing
    def missing_for_meeting(self) -> list[tuple[str, str]]:
        """(setting name, how to fix it in plain words) for everything a live meeting needs."""
        missing: list[tuple[str, str]] = []
        if not self.recall_api_key:
            missing.append(("RECALL_API_KEY", "the Recall.ai key that sends the meeting bot; run ~/Horus/configure-voice"))
        if self.recall_region not in RECALL_REGIONS:
            missing.append(("RECALL_REGION", f"must be one of {', '.join(RECALL_REGIONS)}"))
        if not self.anthropic_api_key:
            missing.append(("ANTHROPIC_API_KEY", "the Anthropic key for the fast spoken tier; run ~/Horus/configure-voice"))
        if not self.elevenlabs_api_key:
            missing.append(("ELEVENLABS_API_KEY", "the ElevenLabs key for hearing and speaking; run ~/Horus/configure-voice"))
        if not self.public_url:
            missing.append(("HORUS_VOICE_PUBLIC_URL", "the public https address of this service; start the tunnel with ~/Horus/tunnel"))
        elif not self.public_url.startswith("https://"):
            missing.append(("HORUS_VOICE_PUBLIC_URL", "must start with https:// so the meeting bot can reach it"))
        return missing

    def missing_voice(self, language: str) -> Optional[tuple[str, str]]:
        if self.voice_for(language):
            return None
        name = "ELEVENLABS_VOICE_ID_EN" if (language or "ar").lower().startswith("en") else "ELEVENLABS_VOICE_ID_AR"
        return (name, "the voice Horus speaks with in this language; run ~/Horus/configure-voice")

    def describe(self) -> dict:
        """Names and presence only. Safe to print."""

        def flag(value) -> str:
            return "set" if value else "not set"

        return {
            "env_file": str(self.env_file) if self.env_file else "(none found)",
            "RECALL_API_KEY": flag(self.recall_api_key),
            "RECALL_REGION": self.recall_region,
            "RECALL_WEBHOOK_SECRET": flag(self.recall_webhook_secret),
            "ANTHROPIC_API_KEY": flag(self.anthropic_api_key),
            "HORUS_VOICE_FAST_MODEL": self.fast_model,
            "HORUS_VOICE_FAST_THINKING": self.fast_thinking,
            "ELEVENLABS_API_KEY": flag(self.elevenlabs_api_key),
            "ELEVENLABS_VOICE_ID_AR": flag(self.voice_id_ar) if self.voice_id_ar or not self.voice_id_default else "not set (using ELEVENLABS_VOICE_ID, which is not an Egyptian voice)",
            "ELEVENLABS_VOICE_ID_EN": flag(self.voice_id_en) if self.voice_id_en or not self.voice_id_default else "not set (using ELEVENLABS_VOICE_ID)",
            "HORUS_VOICE_TTS_MODEL": self.tts_model,
            "HORUS_VOICE_STT_MODEL": self.stt_model,
            "HORUS_VOICE_PUBLIC_URL": self.public_url or "not set",
            "HORUS_VOICE_HOST": self.host,
            "HORUS_VOICE_PORT": self.port,
            "HORUS_VOICE_URL": self.service_url,
            "HORUS_VOICE_CONTROL_TOKEN": flag(self.control_token) if self.control_token else ("local file" if self.token_file().is_file() else "not set"),
            "HORUS_VOICE_ICE_SERVERS": (f"{len(self.ice_servers)} configured" if self.ice_servers else "default") + (", with the public STUN server" if len(self.webrtc_ice_servers()) > len(self.ice_servers) else ""),
            "HORUS_VOICE_MAX_MEETINGS": f"{self.max_meetings} at a time",
            "HORUS_VOICE_TURN": f"{self.turn_mode} (a turn ends after {self.turn_min_silence_s:.1f} to {self.turn_max_silence_s:.1f} s of silence)" if self.turn_mode == "smart" else f"silence ({self.turn_max_silence_s:.1f} s)",
            "HORUS_BOT_NAME": self.bot_name,
            "HORUS_VOICE_TRANSPORT": "page (Horus's own page in the meeting bot)" if self.voice_transport == "page" else "recall (Recall.ai's own voice client)",
        }


def parse_ice_servers(raw: Optional[str]) -> list:
    """Accepts a JSON list ([{"urls": "turn:host:3478", "username": "u", "credential": "p"}]) or a
    comma-separated list of stun:/turn: URLs. Returns a list of dicts with `urls` and optional
    `username` and `credential`."""
    raw = (raw or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise ValueError("HORUS_VOICE_ICE_SERVERS is not valid JSON") from exc
        servers = []
        for item in parsed:
            if isinstance(item, str):
                servers.append({"urls": item})
            elif isinstance(item, dict) and item.get("urls"):
                servers.append({k: item[k] for k in ("urls", "username", "credential") if item.get(k)})
        return servers
    return [{"urls": part.strip()} for part in raw.split(",") if part.strip()]
