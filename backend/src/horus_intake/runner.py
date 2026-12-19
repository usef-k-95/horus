"""Running the Principal unattended: one supervised `claude -p` process per engagement at a time.

Every unattended run, the kick-off included, goes through here:

- the child gets a clean environment built from a short list of names, so nothing from the watcher's own
  environment reaches it: not the Python environment variables that once let a foreign tool rebuild its project
  into the Horus environment (UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV), not the keys in backend/.env, not an API key
  that would silently change who pays for the run;
- the Horus commands are put on its PATH by plain name through small launchers, so the permission rules can name
  them (`horus send`, `horus-mail inbox`) and the session never needs a path or an environment variable in front;
- a supervisor process stays with the run: it holds the engagement's lock for as long as the run lives, stops a run
  that has gone silent or run too long, makes way for a meeting that comes due, and always writes how it ended."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from . import reader
from .client import config_dir

# ---- the child's environment ------------------------------------------------------------------------------
# Names that may pass from the watcher to the session. Everything else is dropped.
KEEP_ENV = (
    "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "TZ", "LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "__CF_USER_TEXT_ENCODING",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "no_proxy", "all_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE",
    "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
    "HORUS_CONFIG_DIR", "HORUS_BACKEND_DIR", "HORUS_NO_NOTIFY",
)
# Never passed, even when the operator lists them in HORUS_AUTOPILOT_PASS_ENV.
NEVER_ENV = ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "VIRTUAL_ENV_PROMPT", "PYTHONHOME", "PYTHONPATH")
SYSTEM_PATH = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
SHIM_COMMANDS = ("horus", "horus-mail", "horus-meet", "horus-render", "horus-calendar", "horus-voice", "horus-evidence")
# How long Claude Code waits for a tool server to start (its default is 30 seconds). The state server has taken from
# under a second to over 30 when the Mac was busy (the watcher is a background job, which macOS throttles), and a run
# whose state server missed the limit could not work at all. The operator may pass another value in MCP_TIMEOUT.
MCP_START_TIMEOUT_MS = "120000"


def clean_path(value: Optional[str], base: Optional[Mapping[str, str]] = None) -> str:
    """PATH without any virtual environment's bin folder (the watcher runs inside one), with the system folders present."""
    entries: list[str] = []
    venv_bins = {str(Path(v) / "bin") for v in ((os.environ if base is None else base).get("VIRTUAL_ENV"), (os.environ if base is None else base).get("UV_PROJECT_ENVIRONMENT")) if v}
    for entry in (value or "").split(os.pathsep):
        if not entry or entry in entries:
            continue
        if entry in venv_bins or (Path(entry).parent / "pyvenv.cfg").exists():
            continue
        entries.append(entry)
    entries += [p for p in SYSTEM_PATH if p not in entries]
    return os.pathsep.join(entries)


def child_env(base: Optional[Mapping[str, str]] = None, *, workspace: Optional[Path] = None, run_id: Optional[str] = None, reason: Optional[str] = None, shim_dir: Optional[Path] = None) -> dict[str, str]:
    """The environment of an unattended session (and of the supervisor that starts it)."""
    base = dict(os.environ if base is None else base)
    extra = {name for name in re.split(r"[,\s]+", base.get("HORUS_AUTOPILOT_PASS_ENV", "")) if name}
    env = {k: v for k, v in base.items() if (k in KEEP_ENV or k in extra) and k not in NEVER_ENV and not k.startswith("UV_")}
    path = clean_path(base.get("PATH"), base)
    env["PATH"] = f"{shim_dir}{os.pathsep}{path}" if shim_dir else path
    env.setdefault("LANG", "en_US.UTF-8")
    env["PYTHONUTF8"] = "1"
    env["DISABLE_AUTOUPDATER"] = "1"
    env.setdefault("MCP_TIMEOUT", MCP_START_TIMEOUT_MS)
    if workspace is not None:
        env["HORUS_WORKSPACE"] = str(workspace)
        env["HORUS_UNATTENDED"] = "1"
        env["HORUS_ACTOR"] = "principal"  # the horus command acts as the Principal here, never as a Supervisor
    if run_id:
        env["HORUS_RUN_ID"] = run_id
        env["HORUS_SESSION_ID"] = run_id
    if reason:
        env["HORUS_WAKE_REASON"] = reason
    return env


def shim_dir() -> Path:
    return config_dir() / "bin"


def ensure_shims(folder: Optional[Path] = None, python: Optional[str] = None) -> Path:
    """Write the launchers that put the Horus commands and the Horus Python on the session's PATH. They live outside
    the repository and are rewritten whenever their content should change (a moved environment, a new command)."""
    folder = folder or shim_dir()
    python = python or sys.executable
    folder.mkdir(parents=True, exist_ok=True)
    note = "# Written by horus-intake for unattended Horus sessions; rewritten on every run, so do not edit.\n"
    wanted = {name: f"#!/bin/sh\n{note}exec {shlex.quote(python)} -P -X utf8 -m horus_intake.shim {name} \"$@\"\n" for name in SHIM_COMMANDS}
    for name in ("python3", "python"):
        wanted[name] = f"#!/bin/sh\n{note}exec {shlex.quote(python)} \"$@\"\n"
    for name, text in wanted.items():
        path = folder / name
        try:
            if path.read_text(encoding="utf-8") == text and os.access(path, os.X_OK):
                continue
        except OSError:
            pass
        tmp = folder / f".{name}.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.chmod(0o755)
        os.replace(tmp, path)
    return folder


# ---- the command ------------------------------------------------------------------------------------------
def build_command(claude_bin: str, *, max_turns: int, system_file: Path, allowed: list[str], denied: list[str], resume: Optional[str] = None, model: Optional[str] = None) -> list[str]:
    cmd = [
        claude_bin, "-p", "--output-format", "stream-json", "--verbose", "--max-turns", str(max_turns),
        "--permission-mode", "acceptEdits", "--permission-prompts", "none", "--append-system-prompt-file", str(system_file),
    ]
    if model:  # otherwise the account's default model
        cmd += ["--model", model]
    cmd += ["--allowedTools", *allowed]
    if denied:
        cmd += ["--disallowedTools", *denied]
    if resume:
        cmd += ["--resume", resume]
    return cmd


def command_model(cmd: list[str]) -> Optional[str]:
    """The --model a run was started with, or None for the account's default."""
    for i, part in enumerate(cmd[:-1]):
        if part == "--model":
            return cmd[i + 1]
    return None


def claude_signed_in(claude_bin: str, timeout: float = 30.0) -> dict:
    """`claude auth status`, asked with the same environment a run would get: {"ok", "method", "expires", "detail"}.
    Current versions print JSON (loggedIn, authMethod, loginExpiresAt); older ones print text."""
    try:
        r = subprocess.run([claude_bin, "auth", "status"], capture_output=True, text=True, timeout=timeout, env=child_env(), stdin=subprocess.DEVNULL)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "method": "", "expires": None, "detail": f"could not run claude: {exc}"}
    out = (r.stdout or "").strip()
    try:
        data = json.loads(out)
        if isinstance(data, dict):
            for key in ("loggedIn", "logged_in", "isLoggedIn", "authenticated"):
                if key in data:
                    return {"ok": bool(data[key]), "method": str(data.get("authMethod") or ""), "expires": data.get("loginExpiresAt"), "detail": ""}
    except ValueError:
        pass
    text = (out + " " + (r.stderr or "")).lower()
    ok = r.returncode == 0 and "not logged in" not in text and "logged out" not in text and "expired" not in text
    return {"ok": ok, "method": "", "expires": None, "detail": (out.splitlines() or [""])[0][:120]}


# ---- locks ------------------------------------------------------------------------------------------------
def acquire_lock(path: Path) -> Optional[int]:
    """Take the lock without waiting. Returns the open descriptor that holds it, or None when someone else has it.
    The lock lives exactly as long as a process keeps that descriptor open, so a crash can never leave it behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def is_locked(path: Path) -> bool:
    """Whether a process holds the lock now. Reads only: a folder with no lock file is left untouched."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)  # shared: two readers asking at once do not see each other
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


# ---- a run ------------------------------------------------------------------------------------------------
@dataclass
class RunSpec:
    code: str
    folder: str
    run_id: str
    reason: str
    command: list[str]
    prompt_file: str
    system_file: str
    log_file: str
    err_file: str
    max_turns: int = 120
    max_seconds: float = 7200.0
    stall_seconds: float = 1800.0
    poll_seconds: float = 2.0
    grace_seconds: float = 20.0
    meeting_check_seconds: float = 30.0
    meeting_lead_minutes: float = 10.0
    resume: Optional[str] = None
    delivering: dict = field(default_factory=dict)
    checkpoint_before: Optional[str] = None
    started_at: Optional[str] = None
    forced: bool = False
    attempt: int = 1

    def save(self, path: Path) -> Path:
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "RunSpec":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    @property
    def ap_dir(self) -> Path:
        return Path(self.folder) / ".horus" / "autopilot"


def process_started(pid: int) -> Optional[str]:
    """When the process with this id started, as `ps` prints it: enough to tell a process from a later one that got the same id."""
    try:
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return None
    return r.stdout.strip() or None


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _terminate(proc: subprocess.Popen, grace: float) -> None:
    """Stop the session and everything it started (it runs in its own process group)."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def _state_tools_failed(log_file: str) -> Optional[bool]:
    """From the first event of the session: True when the engagement-state server did not start, False when it did,
    None while the event has not been written yet."""
    try:
        with open(log_file, "r", encoding="utf-8", errors="ignore") as handle:
            head = handle.read(262144)
    except OSError:
        return None
    for line in head.splitlines():
        if '"init"' not in line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "system" and event.get("subtype") == "init":
            servers = event.get("mcp_servers") or []
            return any("horus-state" in str(s.get("name")) and s.get("status") == "failed" for s in servers if isinstance(s, dict))
    return None if len(head) < 262144 else False


def execute(spec: RunSpec, *, on_started=None, handle_signals: bool = False) -> dict:
    """Run the session to its end and say how it ended. Returns {"exit_status", "ended", "started_at", "ended_at",
    "duration_s"}; `ended` is "exit" when the session finished by itself, otherwise why the supervisor stopped it:
    "stalled", "timeout", "stopped" (the operator), "preempted" (a meeting came due), "tools_failed", "interrupted"."""
    ap_dir = spec.ap_dir
    env = child_env(workspace=Path(spec.folder), run_id=spec.run_id, reason=spec.reason, shim_dir=ensure_shims())
    interrupted = {"flag": False}
    if handle_signals:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, lambda *_: interrupted.__setitem__("flag", True))
    started_wall = reader.utcnow()
    with open(spec.prompt_file, "rb") as stdin, open(spec.log_file, "wb") as out, open(spec.err_file, "wb") as err:
        try:
            proc = subprocess.Popen(spec.command, cwd=spec.folder, stdin=stdin, stdout=out, stderr=err, env=env, start_new_session=True)
        except OSError as exc:
            err.write(f"could not start the claude command: {exc}\n".encode())
            return {"exit_status": 127, "ended": "exit", "started_at": reader.iso(started_wall), "ended_at": reader.iso(reader.utcnow()), "duration_s": 0}
    if on_started:
        on_started(proc.pid)
    started = time.monotonic()
    last_size, last_growth = -1, started
    next_meeting_check = started + spec.meeting_check_seconds
    tools_checked = False
    ended = "exit"
    while True:
        status = proc.poll()
        if status is not None:
            break
        now = time.monotonic()
        size = _size(spec.log_file) + _size(spec.err_file)
        if size != last_size:
            last_size, last_growth = size, now
        if (ap_dir / "stop-requested").exists():
            ended = "stopped"
        elif interrupted["flag"]:
            ended = "interrupted"
        elif now - started > spec.max_seconds:
            ended = "timeout"
        elif now - last_growth > spec.stall_seconds:
            ended = "stalled"
        else:
            if not tools_checked and size:
                failed = _state_tools_failed(spec.log_file)
                tools_checked = failed is not None
                if failed:
                    ended = "tools_failed"
            if ended == "exit" and spec.reason != "meeting_due" and now >= next_meeting_check:
                next_meeting_check = now + spec.meeting_check_seconds
                if reader.upcoming_meetings(Path(spec.folder), reader.utcnow(), within_minutes=spec.meeting_lead_minutes, late_minutes=0):
                    ended = "preempted"
        if ended != "exit":
            _terminate(proc, spec.grace_seconds)
            status = proc.returncode
            break
        time.sleep(spec.poll_seconds)
    try:  # anything the session left running goes with it
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    ended_wall = reader.utcnow()
    return {"exit_status": status, "ended": ended, "started_at": reader.iso(started_wall), "ended_at": reader.iso(ended_wall), "duration_s": int(time.monotonic() - started)}


def spawn_supervisor(spec_path: Path, lock_fd: int) -> int:
    """Start the supervisor detached from the watcher (its own session, a clean environment) and hand it the lock."""
    out_path = config_dir() / "autopilot" / "supervisor.log"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "ab") as out:
        proc = subprocess.Popen(
            [sys.executable, "-P", "-m", "horus_intake", "autopilot", "exec", str(spec_path), "--lock-fd", str(lock_fd)],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=child_env(), cwd="/", start_new_session=True, pass_fds=[lock_fd],
        )
    return proc.pid


# ---- reading a finished run ---------------------------------------------------------------------------------
AUTH_MARKS = (
    "not logged in", "please run /login", "failed to authenticate", "authentication_failed", "authentication_error", "login reached its time limit",
    "invalid api key", "oauth token has expired", "claude auth login",
)
LIMIT_RE = re.compile(r"usage limit|hit your limit|limit reached|out of extra usage|rate limit exceeded", re.I)
# One model's own limit, which another model does not share: "You've hit your Fable limit · resets ... Switch to another model"
MODEL_LIMIT_RE = re.compile(r"hit your ([A-Za-z][A-Za-z0-9 .\-]{0,30}?) limit\b[^\n]*?switch to another model", re.I)


def summarise_run(log_path: Path) -> dict:
    """What the stream-json log of a run says: the result, the cost and turns, the session id, what was refused, and
    whether the run could not work at all (no sign-in, usage limit)."""
    log_path = Path(log_path)
    summary = {
        "log": str(log_path), "result": "", "is_error": None, "subtype": None, "terminal_reason": None, "num_turns": None, "cost_usd": None,
        "duration_s": None, "session_id": None, "denials": [], "mcp_failed": [], "api_errors": [], "signed_out": False, "usage_limited": False,
        "limit_resets_at": None, "limit_type": None, "limit_model": None, "model": None, "events": 0, "has_result": False, "last_text": "", "activity": 0,
    }
    try:
        text = log_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        text = ""
    err_path = log_path.with_suffix(".err")
    try:
        err_text = err_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        err_text = ""
    api_errors: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        summary["events"] += 1
        kind = event.get("type")
        if event.get("session_id") and not summary["session_id"]:
            summary["session_id"] = event["session_id"]
        if kind == "system" and event.get("subtype") == "init":
            summary["model"] = event.get("model") or summary["model"]
            summary["mcp_failed"] = [str(s.get("name")) for s in (event.get("mcp_servers") or []) if isinstance(s, dict) and s.get("status") == "failed"]
        elif kind == "system" and event.get("subtype") == "api_retry":
            if event.get("error"):
                api_errors.append(str(event["error"]))
        elif kind == "rate_limit_event":
            info = event.get("rate_limit_info") or {}
            if info.get("status") == "rejected":
                summary["usage_limited"] = True
                summary["limit_resets_at"] = info.get("resetsAt") or summary["limit_resets_at"]
                summary["limit_type"] = info.get("rateLimitType") or summary["limit_type"]
        elif kind == "assistant":
            if not event.get("parent_tool_use_id"):
                summary["activity"] += 1
            for block in ((event.get("message") or {}).get("content") or []):
                if isinstance(block, dict) and block.get("type") == "text" and (block.get("text") or "").strip() and not event.get("parent_tool_use_id"):
                    summary["last_text"] = block["text"].strip()[:400]
        elif kind == "result":
            summary.update(
                has_result=True,
                result=str(event.get("result") or "")[:4000],
                is_error=bool(event.get("is_error")),
                subtype=event.get("subtype"),
                terminal_reason=event.get("terminal_reason"),
                num_turns=event.get("num_turns"),
                cost_usd=event.get("total_cost_usd"),
                duration_s=round((event.get("duration_ms") or 0) / 1000),
                session_id=event.get("session_id") or summary["session_id"],
            )
            denials = []
            for denial in event.get("permission_denials") or []:
                if not isinstance(denial, dict):
                    continue
                label = str(denial.get("tool_name") or "tool")
                command = (denial.get("tool_input") or {}).get("command") if isinstance(denial.get("tool_input"), dict) else None
                if command:
                    label += ": " + " ".join(str(command).split())[:70]
                denials.append(label)
            summary["denials"] = denials[:40]
    summary["api_errors"] = sorted(set(api_errors))
    failed_text = (summary["result"] if summary["is_error"] or not summary["has_result"] else "") + "\n" + err_text
    lowered = failed_text.lower()
    if "authentication_failed" in api_errors or any(mark in lowered for mark in AUTH_MARKS):
        summary["signed_out"] = True
    if LIMIT_RE.search(failed_text):
        summary["usage_limited"] = True
    own = MODEL_LIMIT_RE.search(failed_text)
    if own:
        summary["usage_limited"], summary["limit_model"] = True, own.group(1).strip()
    if not summary["result"] and err_text.strip():
        summary["result"] = err_text.strip()[-2000:]
    return summary


FAILURES = ("stalled", "timeout", "tools_failed", "error")
UNFINISHED = ("turn_limit", "preempted", "interrupted", "stalled", "timeout", "error")


def classify(run: dict, summary: dict) -> str:
    """One word for how a run ended. Not failures: ok, turn_limit, preempted, stopped, interrupted, and the two that are
    nobody's fault in the engagement (signed_out, usage_limit). Failures, retried with backoff: stalled, timeout,
    tools_failed, error."""
    ended = run.get("ended")
    if ended in ("stopped", "preempted", "interrupted", "tools_failed"):
        return ended
    if summary.get("signed_out"):
        return "signed_out"
    if summary.get("usage_limited") and (summary.get("is_error") or not summary.get("has_result")):
        return "usage_limit"
    if ended in ("stalled", "timeout"):
        return ended
    if summary.get("subtype") == "error_max_turns" or summary.get("terminal_reason") in ("max_turns", "turn_limit"):
        return "turn_limit"
    if run.get("exit_status") == 0 and summary.get("has_result") and not summary.get("is_error"):
        return "ok"
    return "error"
