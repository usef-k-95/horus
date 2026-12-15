"""Settings and the HTTP client for the site's intake API (web/worker/worker-src.js), and the permission lists
for unattended Principal sessions (kick-off and autopilot wakes)."""

from __future__ import annotations

import glob
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND / ".env"


def config_dir() -> Path:
    """What belongs to this Mac rather than to one engagement: the intake ledger, the log, the autopilot's own files."""
    return Path(os.environ.get("HORUS_CONFIG_DIR") or (Path.home() / ".horus")).expanduser()


# ---- what an unattended Principal session may use ------------------------------------------------
# Nobody can answer a permission prompt in these sessions (--permission-prompts none), so anything that is not on
# this list is simply unavailable. The list has three parts.
#
# 1. Files, research, delegation, the engagement state, and a short set of shell commands. `curl` and `cat` are out:
#    these sessions read untrusted web pages, and `cat` piped to `curl` would read the settings file and send it off
#    the machine in one allowed command. Reading goes through the Read tool (which refuses the key files) and every
#    download through `horus-evidence`. `python3` stays for analysis: it is the known gap, see DENIED_TOOLS.
BASE_TOOLS = [
    "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "LS", "WebSearch", "WebFetch", "Agent", "Task", "Skill", "TodoWrite",
    "mcp__plugin_horus_horus-state", "mcp__horus-state",
    "Bash(python3:*)", "Bash(git:*)", "Bash(ls:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(wc:*)",
    "Bash(file:*)", "Bash(find:*)", "Bash(grep:*)", "Bash(mkdir:*)", "Bash(cp:*)", "Bash(mv:*)", "Bash(shasum:*)", "Bash(date:*)",
]
# 2. New with the autonomy decision (Horus acts without the operator's consent): the Horus commands that send, read
#    the mailbox, schedule, render and run meetings, each by its plain name. Sending goes through `horus send COM-...`
#    only, because that command carries the safeguards (recorded recipients, daily cap, blind copy to the operator);
#    the raw sender `horus-mail send` stays out. Reading commands of `horus` are listed one by one so that the
#    supervisor's commands (approve, reject, settings, init, meet) are not swept in by a prefix.
AUTONOMY_TOOLS = [
    "mcp__plugin_horus_horus-meet", "mcp__horus-meet", "mcp__plugin_horus_horus-voice", "mcp__horus-voice",
    "Bash(horus send:*)",
    "Bash(horus status:*)", "Bash(horus view:*)", "Bash(horus validate:*)", "Bash(horus list:*)", "Bash(horus get:*)",
    "Bash(horus gates:*)", "Bash(horus events:*)", "Bash(horus approvals:*)", "Bash(horus checkpoint:*)", "Bash(horus export:*)",
    "Bash(horus reindex:*)",
    "Bash(horus-mail inbox:*)", "Bash(horus-mail fetch:*)", "Bash(horus-mail list:*)", "Bash(horus-mail parse-ics:*)", "Bash(horus-mail check:*)",
    "Bash(horus-calendar:*)", "Bash(horus-render:*)", "Bash(horus-meet:*)", "Bash(horus-voice:*)", "Bash(horus-evidence:*)",
]
DEFAULT_TOOLS = BASE_TOOLS + AUTONOMY_TOOLS

# 3. Refused whatever else is allowed (deny wins over allow). An unattended session has no supervisor in it, so it
#    must not decide an approval, change the autonomy profile, send around the state, or drive the watcher itself.
#    These are guard rails against a well-meaning shortcut, not a security boundary: `python3` is allowed, and a
#    determined session could reach the same code through it. The boundary belongs in the tools themselves.
DENIED_TOOLS = [
    "Bash(horus approve:*)", "Bash(horus reject:*)", "Bash(horus settings:*)", "Bash(horus init:*)", "Bash(horus meet:*)",
    "Bash(horus send --approve*)", "Bash(horus send * --approve*)", "Bash(horus send --reject*)", "Bash(horus send * --reject*)",
    "Bash(horus-mail send:*)", "Bash(horus-intake:*)",
    "Bash(git push:*)", "Bash(git remote:*)",  # nothing in an engagement is ever sent to a repository
    "mcp__plugin_horus_horus-state__decide_approval", "mcp__horus-state__decide_approval",
]


def denied_tools() -> list[str]:
    """The fixed refusals plus the places where keys live: the backend settings file and this Mac's Horus folder."""
    secrets = [f"Read(/{ENV_FILE})", f"Read(/{config_dir()}/**)"]
    return list(DENIED_TOOLS) + secrets


def find_claude() -> Optional[str]:
    """The claude command: PATH first, then the copy bundled with the Claude desktop app (newest version)."""
    forced = os.getenv("HORUS_CLAUDE_BIN")
    if forced and os.access(forced, os.X_OK):
        return forced
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    pattern = str(Path.home() / "Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude")

    def version_key(path: str):
        m = re.search(r"/claude-code/([^/]+)/", path)
        return tuple(int(p) if p.isdigit() else 0 for p in (m.group(1).split(".") if m else []))

    found = [p for p in glob.glob(pattern) if os.access(p, os.X_OK)]
    return sorted(found, key=version_key)[-1] if found else None


@dataclass
class IntakeSettings:
    site_url: str = ""
    token: str = ""
    autostart: bool = True
    auto_ack: bool = True
    max_turns: int = 150
    allowed_tools: list = field(default_factory=lambda: list(DEFAULT_TOOLS))
    denied_tools: list = field(default_factory=denied_tools)
    claude_bin: Optional[str] = None
    engagements_dir: Path = field(default_factory=lambda: Path.home() / "Horus" / "engagements")
    notify_email: str = ""
    mail_user: str = ""
    operator_email: str = ""

    @classmethod
    def load(cls) -> "IntakeSettings":
        load_dotenv(ENV_FILE, override=False)

        def flag(key: str, default: bool) -> bool:
            value = (os.getenv(key) or "").strip().lower()
            return default if not value else value not in ("0", "false", "no", "off")

        tools = (os.getenv("HORUS_INTAKE_ALLOWED_TOOLS") or "").split()
        return cls(
            site_url=(os.getenv("HORUS_SITE_URL") or "").strip().rstrip("/"),
            token=(os.getenv("HORUS_INTAKE_TOKEN") or "").strip(),
            autostart=flag("HORUS_INTAKE_AUTOSTART", True),
            auto_ack=flag("HORUS_INTAKE_AUTO_ACK", True),
            max_turns=int(os.getenv("HORUS_INTAKE_MAX_TURNS") or 150),
            allowed_tools=tools or list(DEFAULT_TOOLS),
            denied_tools=denied_tools(),
            claude_bin=find_claude(),
            engagements_dir=Path(os.getenv("HORUS_ENGAGEMENTS_DIR") or (Path.home() / "Horus" / "engagements")).expanduser(),
            notify_email=(os.getenv("HORUS_INTAKE_NOTIFY_EMAIL") or os.getenv("HORUS_MAIL_USER") or "").strip(),
            mail_user=(os.getenv("HORUS_MAIL_USER") or "").strip(),
            operator_email=(os.getenv("HORUS_OPERATOR_EMAIL") or "").strip(),
        )

    def missing(self) -> list[str]:
        out = []
        if not self.site_url:
            out.append("HORUS_SITE_URL (set by ~/Horus/deploy-site)")
        if not self.token:
            out.append("HORUS_INTAKE_TOKEN (set by ~/Horus/configure-site)")
        return out


class SiteClient:
    """Talks to the deployed site. Unauthenticated: health and submit. Bearer token: pending, get, download, ack."""

    def __init__(self, base_url: str, token: str = "", timeout: float = 60.0) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self._http = httpx.Client(timeout=timeout, headers={"Accept": "application/json", "User-Agent": "horus-intake"}, follow_redirects=True)

    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def health(self) -> dict:
        r = self._http.get(f"{self.base}/api/health")
        r.raise_for_status()
        return r.json()

    def pending(self) -> list[dict]:
        r = self._http.get(f"{self.base}/api/intake/pending", headers=self._auth())
        r.raise_for_status()
        return r.json().get("requests", [])

    def get(self, request_id: str) -> dict:
        r = self._http.get(f"{self.base}/api/intake/requests/{request_id}", headers=self._auth())
        r.raise_for_status()
        return r.json()["request"]

    def download(self, request_id: str, dest_dir: Path, fallback_name: str = "scope") -> Optional[Path]:
        with self._http.stream("GET", f"{self.base}/api/intake/requests/{request_id}/file", headers=self._auth()) as r:
            if r.status_code == 404:
                return None
            r.raise_for_status()
            name = fallback_name
            m = re.search(r'filename="([^"]+)"', r.headers.get("content-disposition", ""))
            if m:
                name = m.group(1)
            name = re.sub(r"[^A-Za-z0-9._ ()-]+", "_", Path(name).name)[:120] or fallback_name
            dest_dir.mkdir(parents=True, exist_ok=True)
            target = dest_dir / name
            counter = 1
            while target.exists():
                target = dest_dir / f"{Path(name).stem}-{counter}{Path(name).suffix}"
                counter += 1
            with target.open("wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
            return target

    def ack(self, request_id: str, status: str = "taken", engagement: Optional[str] = None, note: Optional[str] = None) -> dict:
        body = {"status": status}
        if engagement:
            body["engagement"] = engagement
        if note:
            body["note"] = note
        r = self._http.post(f"{self.base}/api/intake/requests/{request_id}/ack", headers=self._auth(), json=body)
        r.raise_for_status()
        return r.json()["request"]

    def submit(self, kind: str, fields: dict, file: Optional[tuple] = None) -> dict:
        """Post a request exactly as the website form does. `file` is (name, bytes, content_type)."""
        data = {k: str(v) for k, v in fields.items()}
        data["kind"] = kind
        files = {"scope_file": file} if file else None
        r = self._http.post(f"{self.base}/api/requests", data=data, files=files)
        try:
            payload = r.json()
        except ValueError:
            payload = {"ok": False, "error": r.text[:300]}
        payload["http_status"] = r.status_code
        return payload
