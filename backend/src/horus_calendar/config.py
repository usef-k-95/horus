"""Settings for scheduling, read from the environment and backend/.env (the same file the other packages use).

Values are never printed. `missing()` explains in plain language what is not configured;
`describe()` gives a redacted picture for `horus-calendar check`.

Google can be authorised in two ways. If the sign-in file exists it is used (the recommended way: a one-time
browser sign-in as the Horus mailbox user). Otherwise, if a service-account key file exists, domain-wide
delegation is used (the alternative, for a Google Cloud organisation that allows key files)."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from dotenv import dotenv_values

DEFAULT_SA_FILE = "~/.horus/google-service-account.json"
DEFAULT_OAUTH_CLIENT_FILE = "~/.horus/google-oauth-client.json"
DEFAULT_OAUTH_TOKEN_FILE = "~/.horus/google-oauth.json"

SETUP_COMMAND = "~/Horus/configure-calendar"
SETUP_GUIDE = "backend/src/horus_calendar/SETUP.md"

MEET_ACCESS_TYPES = ("OPEN", "TRUSTED", "RESTRICTED")

# Every name this package reads. Reported to the coordinator as names only.
SETTING_NAMES = (
    "HORUS_GOOGLE_USER",
    "HORUS_GOOGLE_OAUTH_CLIENT_FILE",
    "HORUS_GOOGLE_OAUTH_TOKEN_FILE",
    "HORUS_GOOGLE_SA_FILE",
    "ZOOM_ACCOUNT_ID",
    "ZOOM_CLIENT_ID",
    "ZOOM_CLIENT_SECRET",
    "ZOOM_USER",
    "HORUS_MEET_ACCESS_TYPE",
    "HORUS_MEET_BOT_ACCOUNT",
    "HORUS_OPERATOR_EMAIL",
    "HORUS_INTAKE_NOTIFY_EMAIL",
    "HORUS_MAIL_USER",
    "HORUS_MAIL_FROM_ADDRESS",
    "HORUS_MAIL_FROM_NAME",
)


def _find_env_file(start: Optional[Path] = None) -> Optional[Path]:
    """backend/.env: looked for upwards from the current folder (the backend commands run from backend/),
    then beside this package, then where ~/.horus/config says the backend lives."""
    start = start or Path.cwd()
    for folder in [start, *start.parents]:
        candidate = folder / ".env"
        if candidate.is_file():
            return candidate
    here = Path(__file__).resolve()
    for folder in here.parents[1:4]:
        candidate = folder / ".env"
        if candidate.is_file():
            return candidate
    backend = os.environ.get("HORUS_BACKEND_DIR")
    if not backend:
        pointer = Path.home() / ".horus" / "config"
        if pointer.is_file():
            backend = (dotenv_values(pointer) or {}).get("HORUS_BACKEND_DIR")
    if backend and (Path(backend) / ".env").is_file():
        return Path(backend) / ".env"
    return None


def _path(value: Optional[str], default: str) -> Path:
    return Path(value or default).expanduser()


def file_is_private(path: Path) -> bool:
    """True when only the owner can read the file (mode 600 or stricter)."""
    try:
        return stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
    except OSError:
        return False


@dataclass
class CalendarSettings:
    google_user: Optional[str] = None
    google_oauth_client_file: Path = field(default_factory=lambda: _path(None, DEFAULT_OAUTH_CLIENT_FILE))
    google_oauth_token_file: Path = field(default_factory=lambda: _path(None, DEFAULT_OAUTH_TOKEN_FILE))
    google_sa_file: Path = field(default_factory=lambda: _path(None, DEFAULT_SA_FILE))
    zoom_account_id: Optional[str] = None
    zoom_client_id: Optional[str] = None
    zoom_client_secret: Optional[str] = field(default=None, repr=False)
    zoom_user: Optional[str] = None
    meet_access_type: str = "OPEN"
    meet_bot_account: Optional[str] = None
    operator_email: Optional[str] = None
    mail_user: Optional[str] = None
    mail_from_address: Optional[str] = None
    mail_from_name: Optional[str] = None
    env_file: Optional[Path] = field(default=None, repr=False)

    # ---- loading ---------------------------------------------------------------------------
    @classmethod
    def load(cls, env_path: Optional[Path] = None, environ: Optional[Mapping[str, str]] = None) -> "CalendarSettings":
        """Environment variables win over the file, an empty one included (it switches the setting off), as in the
        other Horus packages. Nothing is written into the process environment."""
        env_file = Path(env_path) if env_path else _find_env_file()
        values: dict[str, str] = {}
        if env_file and env_file.is_file():
            values.update({k: v for k, v in dotenv_values(env_file).items() if v and k in SETTING_NAMES})  # nothing else in the file is kept
        source = os.environ if environ is None else environ
        values.update({k: v for k, v in source.items() if k in SETTING_NAMES})

        def get(name: str) -> Optional[str]:
            value = (values.get(name) or "").strip()
            return value or None

        access = (get("HORUS_MEET_ACCESS_TYPE") or "OPEN").upper()
        return cls(
            google_user=get("HORUS_GOOGLE_USER") or get("HORUS_MAIL_USER"),
            google_oauth_client_file=_path(get("HORUS_GOOGLE_OAUTH_CLIENT_FILE"), DEFAULT_OAUTH_CLIENT_FILE),
            google_oauth_token_file=_path(get("HORUS_GOOGLE_OAUTH_TOKEN_FILE"), DEFAULT_OAUTH_TOKEN_FILE),
            google_sa_file=_path(get("HORUS_GOOGLE_SA_FILE"), DEFAULT_SA_FILE),
            zoom_account_id=get("ZOOM_ACCOUNT_ID"),
            zoom_client_id=get("ZOOM_CLIENT_ID"),
            zoom_client_secret=get("ZOOM_CLIENT_SECRET"),
            zoom_user=get("ZOOM_USER"),
            meet_access_type=access if access in MEET_ACCESS_TYPES else "OPEN",
            meet_bot_account=get("HORUS_MEET_BOT_ACCOUNT"),
            operator_email=get("HORUS_OPERATOR_EMAIL") or get("HORUS_INTAKE_NOTIFY_EMAIL"),  # the same fallback as horus_mail
            mail_user=get("HORUS_MAIL_USER"),
            mail_from_address=get("HORUS_MAIL_FROM_ADDRESS"),
            mail_from_name=get("HORUS_MAIL_FROM_NAME"),
            env_file=env_file,
        )

    # ---- Google ----------------------------------------------------------------------------
    def google_mode(self) -> Optional[str]:
        """"oauth" when the sign-in file exists; else "service_account" when the key file exists; else None."""
        if self.google_oauth_token_file.is_file():
            return "oauth"
        if self.google_sa_file.is_file():
            return "service_account"
        return None

    def google_ready(self) -> bool:
        return not self.google_missing()

    def google_missing(self) -> list[str]:
        mode = self.google_mode()
        if mode == "oauth":
            return []
        if mode == "service_account":
            if not self.google_user:
                return [
                    "The address of the Horus mailbox is not set (HORUS_GOOGLE_USER). The service account has to act as "
                    f"that Google Workspace user. Run {SETUP_COMMAND} and enter the address."
                ]
            return []
        if self.google_oauth_client_file.is_file():
            return [
                "The Google client file is in place, but the one-time Google sign-in has not been done yet. "
                f"Run {SETUP_COMMAND}: it opens the browser once, you sign in as the Horus mailbox user and allow access."
            ]
        return [
            "Google Calendar is not connected. Horus needs either a one-time Google sign-in as the Horus mailbox user "
            "(recommended) or a service-account key file. "
            f"Follow {SETUP_GUIDE}, then run {SETUP_COMMAND}."
        ]

    # ---- Zoom ------------------------------------------------------------------------------
    def zoom_values(self) -> dict[str, Optional[str]]:
        return {
            "ZOOM_ACCOUNT_ID": self.zoom_account_id,
            "ZOOM_CLIENT_ID": self.zoom_client_id,
            "ZOOM_CLIENT_SECRET": self.zoom_client_secret,
            "ZOOM_USER": self.zoom_user,
        }

    def zoom_started(self) -> bool:
        return any(self.zoom_values().values())

    def zoom_ready(self) -> bool:
        return all(self.zoom_values().values())

    def zoom_missing(self) -> list[str]:
        empty = [name for name, value in self.zoom_values().items() if not value]
        if not empty:
            return []
        if len(empty) == 4:
            return [
                "Zoom is not connected (optional: only needed for meetings on Zoom). It needs a Zoom Pro account and a "
                f"Server-to-Server OAuth app; the steps are in {SETUP_GUIDE}. Then run {SETUP_COMMAND} and answer the Zoom questions."
            ]
        return [f"Zoom is only partly set: {', '.join(empty)} {'is' if len(empty) == 1 else 'are'} empty. Run {SETUP_COMMAND} and answer the Zoom questions again."]

    # ---- summary ---------------------------------------------------------------------------
    def missing(self) -> dict[str, list[str]]:
        """What is not configured, in plain language, by area. Empty lists mean ready."""
        return {"google": self.google_missing(), "zoom": self.zoom_missing()}

    def contact_email(self) -> Optional[str]:
        """The address guests are told to write to."""
        return self.mail_from_address or self.mail_user or self.google_user

    def describe(self) -> dict:
        """What is set, without any secret value."""
        mode = self.google_mode()
        return {
            "env_file": str(self.env_file) if self.env_file else None,
            "google": {
                "mode": mode,
                "user": self.google_user,
                "oauth_client_file": {"path": str(self.google_oauth_client_file), "present": self.google_oauth_client_file.is_file()},
                "oauth_token_file": {
                    "path": str(self.google_oauth_token_file),
                    "present": self.google_oauth_token_file.is_file(),
                    "private": file_is_private(self.google_oauth_token_file) if self.google_oauth_token_file.is_file() else None,
                },
                "service_account_file": {
                    "path": str(self.google_sa_file),
                    "present": self.google_sa_file.is_file(),
                    "private": file_is_private(self.google_sa_file) if self.google_sa_file.is_file() else None,
                },
                "meet_access_type": self.meet_access_type,
                "meet_bot_account": self.meet_bot_account,
            },
            "zoom": {name: ("set" if value else "empty") for name, value in self.zoom_values().items()} | {"host": self.zoom_user},
            "operator_email": "set" if self.operator_email else "empty",
        }


# ---- private files (keys and tokens live in ~/.horus with mode 600, never in the repository) ----------

def write_private_text(path: Path, text: str) -> None:
    """Write a file only its owner can read, atomically (a crash never leaves half a file)."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
