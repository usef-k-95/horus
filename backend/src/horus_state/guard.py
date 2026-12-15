"""What the plugin's hooks decide: the outbound guard (PreToolUse), the session context (SessionStart) and the check
after a worker finishes (SubagentStop).

    python -m horus_state.guard pre-tool-use | session-start | subagent-stop        (the hook's JSON on stdin)

The guard runs before shell commands and state writes, so its common path imports only the standard library and
PyYAML and answers in tens of milliseconds. It reads the engagement's own files; it never writes and never sends.

What the outbound guard decides, inside an engagement folder (outside one it has no opinion):

* `horus send COM-…`, one plain command, from the Principal: allowed without a prompt when the email's action class
  is at level `auto` or `notify`. The command itself applies the safeguards (recorded recipients, daily cap, quality
  rule 5 on attachments), blind-copies the operator and writes the audit record. At `approve` or `human` the same
  command only previews, so the guard has nothing to add.
* The Supervisor's decisions (`--approve`, `--reject`, `horus approve`, `horus reject`, `horus resume`, changing the
  autonomy profile or the send caps, acting under a supervisor or system actor name): a person is asked. A session
  with nobody in it cannot answer, so there they are refused.
* A send that does not go through `horus send` (`horus-mail send`, a mail connector): allowed without a prompt only
  when it matches an unsent outbound email recorded in the state whose level is `auto` or `notify` and which passes
  the same safeguards; a connector additionally only while Horus has no mailbox of its own, because a connector
  sends from its own account. Anything else that would send is asked about, as before.
* A paused engagement sends nothing, and workers (researcher, analyst, producer, interviewer) never send."""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Iterable, Optional

FREE_LEVELS = ("auto", "notify")
UNSENT = ("draft", "pending_approval", "approved")
WORKERS = ("researcher", "analyst", "producer", "interviewer")
# the action class an email is sent under when the record does not name one (the same table as rules.py)
EMAIL_CLASS = {"client_pm": "client_pm_email", "client_dm": "decision_maker_email", "stakeholder": "stakeholder_email", "scheduling": "meeting_scheduling", "internal": "state_write", "vendor": "client_pm_email"}
EMAIL_CLASSES = ("client_pm_email", "decision_maker_email", "stakeholder_email", "meeting_scheduling")
HORUS_COMMANDS = {"init", "status", "view", "validate", "approvals", "approve", "reject", "send", "gates", "events", "checkpoint", "export", "reindex", "get", "list", "pause", "resume", "meet", "settings", "schema"}
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
COM_ID = re.compile(r"^COM-[0-9A-Za-z]{1,8}$")
# ways to send mail from a shell that go around the state record
RAW_ROUTES = re.compile(
    r"(?:^|[;&|(`]|\$\()\s*(?:sudo\s+)?(?:/\S*/)?(?:sendmail|msmtp|mailx|swaks|mutt)\b"  # a mail program in command position
    r"|(?:^|[;&|(`]|\$\()\s*(?:/\S*/)?mail\s+-s\b"
    r"|\bcurl\b[^;&|\n]*\bsmtps?://"
    r"|\bpython[0-9.]*\b[\s\S]*?(?:smtplib\.SMTP|\.sendmail\(|\.send_message\(|MailClient\b[\s\S]*?\.(?:send|deliver)\()",
)
STATE_WRITE_TOOLS = ("create", "update", "append", "link", "import_document", "register_version", "release_version", "request_approval", "decide_approval", "set_gate", "set_phase", "checkpoint", "send_email")


# ---- reading the engagement (plain files, no service) --------------------------------------------

def _yaml(path: Path) -> Optional[dict]:
    try:
        import yaml

        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.load(handle, Loader=loader)  # noqa: S506 - a safe loader in both cases
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def engagement_dir(path: Any) -> Optional[Path]:
    """The engagement folder at `path` or up to three levels above it."""
    if not path:
        return None
    try:
        start = Path(str(path)).expanduser()
    except Exception:
        return None
    for candidate in (start, *list(start.parents)[:3]):
        try:
            if (candidate / ".horus" / "engagement.yaml").is_file():
                return candidate
        except OSError:
            return None
    return None


def find_workspace(payload: dict, env: dict, named: Optional[str] = None) -> Optional[Path]:
    for candidate in (named, env.get("HORUS_WORKSPACE"), env.get("CLAUDE_PROJECT_DIR"), payload.get("cwd")):
        found = engagement_dir(candidate)
        if found:
            return found
    return None


def level_for(engagement: dict, action_class: str) -> str:
    """The level for an action class as the state reads it (an engagement from before 0.4 is read upgraded);
    `approve` when the file does not say (the cautious reading)."""
    levels = ((engagement.get("settings") or {}).get("autonomy") or {}).get("levels") or {}
    if levels and str(engagement.get("schema_version") or "0").startswith(("0.1", "0.2", "0.3")):
        from .upgrade import effective_levels

        levels = effective_levels(engagement)
    return str(levels.get(action_class) or "approve")


def email_class(communication: dict) -> str:
    return str(communication.get("action_class") or EMAIL_CLASS.get(str(communication.get("classification") or "client_pm"), "client_pm_email"))


def bare(address: Any) -> str:
    found = ADDRESS.findall(str(address or ""))
    return found[-1].lower() if found else ""


def record_recipients(workspace: Path, communication: dict) -> set[str]:
    out: set[str] = set()
    for entry in list(communication.get("to") or []) + list(communication.get("cc") or []):
        entry = str(entry or "").strip()
        if "@" in entry:
            out.add(bare(entry))
        elif entry.upper().startswith("STK-"):
            person = _yaml(workspace / ".horus" / "stakeholders" / f"{entry}.yaml") or {}
            out.add(bare((person.get("contact") or {}).get("email")))
    out.discard("")
    return out


def unsent_outbound(workspace: Path) -> list[dict]:
    folder = workspace / ".horus" / "communications"
    out = []
    try:
        paths = sorted(folder.glob("COM-*.yaml"))
    except OSError:
        return out
    for path in paths:
        record = _yaml(path)
        if record and record.get("direction") == "outbound" and record.get("status") in UNSENT and (record.get("channel") or "email") == "email":
            out.append(record)
    return out


def _subject_key(subject: Any) -> str:
    text = " ".join(str(subject or "").split()).lower()
    while True:
        stripped = re.sub(r"^(?:re|fw|fwd|رد|إعادة توجيه)\s*:\s*", "", text)
        if stripped == text:
            return text
        text = stripped


def matching_record(workspace: Path, recipients: Iterable[str], subject: Optional[str]) -> Optional[dict]:
    """The unsent outbound email in the state that this raw send is: same subject, and every address it names is a
    recipient of the record."""
    wanted = {bare(r) for r in recipients} - {""}
    if not wanted:
        return None
    for record in unsent_outbound(workspace):
        if subject is not None and _subject_key(subject) != _subject_key(record.get("subject")):
            continue
        if wanted <= record_recipients(workspace, record):
            return record
    return None


# ---- reading a shell command ----------------------------------------------------------------------

class Invocation:
    """One plain Horus command found in a shell command line."""

    def __init__(self, tool: str, args: list[str], workspace: Optional[str], env: dict[str, str], simple: bool, console: bool = False) -> None:
        self.tool = tool  # "horus" or "horus-mail"
        self.args = args
        self.workspace = workspace
        self.env = env
        self.simple = simple  # the whole command line is this one command (optionally after `cd <folder> &&`)
        self.console = console  # the operator's console `~/Horus/send` (tools/send.sh): it only shows an email unless told to decide

    @property
    def subcommand(self) -> str:
        return self.args[0] if self.args else ""

    def option(self, *names: str) -> Optional[str]:
        for i, arg in enumerate(self.args):
            for name in names:
                if arg == name and i + 1 < len(self.args):
                    return self.args[i + 1]
                if arg.startswith(name + "="):
                    return arg.split("=", 1)[1]
        return None

    def options(self, *names: str) -> list[str]:
        out = []
        for i, arg in enumerate(self.args):
            for name in names:
                if arg == name and i + 1 < len(self.args):
                    out.append(self.args[i + 1])
                elif arg.startswith(name + "="):
                    out.append(arg.split("=", 1)[1])
        return out

    def flag(self, *names: str) -> bool:
        return any(arg in names for arg in self.args)


def _split(command: str) -> Optional[list[str]]:
    try:
        return shlex.split(command, posix=True)
    except ValueError:
        return None


def _program(words: list[str]) -> Optional[tuple[str, list[str], Optional[str]]]:
    """(tool, arguments, workspace named by an operator launcher) for a word list that starts a Horus command."""
    if not words:
        return None
    head = words[0]
    name = head.rsplit("/", 1)[-1]
    rest = words[1:]
    if name in ("sh", "bash", "zsh", "dash") and rest:  # a script run through a shell: `sh tools/send.sh …`, `bash -c "…"`
        i = 0
        while i < len(rest) and rest[i].startswith("-") and rest[i] != "-c":
            i += 1
        if i < len(rest) and rest[i] == "-c":
            return _program(_split(rest[i + 1]) or []) if i + 1 < len(rest) else None
        return _program(rest[i:])
    if name in ("uvw", "uv") and rest[:1] == ["run"]:
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[1:]
        return _program(rest)
    if re.fullmatch(r"python[0-9.]*", name):
        i = 0
        while i < len(rest) and rest[i].startswith("-") and rest[i] != "-m":
            i += 1
        if i + 1 < len(rest) and rest[i] == "-m":
            module = rest[i + 1]
            if module in ("horus_state", "horus_state.cli"):
                return "horus", rest[i + 2 :], None
            if module in ("horus_mail", "horus_mail.cli"):
                return "horus-mail", rest[i + 2 :], None
        return None
    launcher = "/Horus/" in head or "/tools/" in head or head.startswith("tools/")
    if name in ("horus", "horus.sh") or (name in ("send", "send.sh") and launcher):
        if name in ("send", "send.sh"):
            rest = ["send", *rest] if not rest or COM_ID.match(rest[0]) or rest[0].startswith("-") else [rest[0], "send", *rest[1:]]
        workspace = None
        if launcher and rest and rest[0] not in HORUS_COMMANDS and not rest[0].startswith("-"):
            workspace = str(Path.home() / "Horus" / "engagements" / rest[0])
            rest = rest[1:]
        return "horus", rest, workspace
    if name == "horus-mail":
        return "horus-mail", rest, None
    return None


def _console_send(words: list[str]) -> bool:
    """True when the words run the operator's console for one email (`~/Horus/send`, `tools/send.sh`)."""
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
        words = words[1:]
    if not words:
        return False
    name = words[0].rsplit("/", 1)[-1]
    if name in ("sh", "bash", "zsh", "dash"):
        rest = [w for w in words[1:] if not w.startswith("-")]
        return _console_send(rest)
    return name in ("send", "send.sh") and ("/Horus/" in words[0] or "/tools/" in words[0] or words[0].startswith("tools/"))


def _console_args(args: list[str], workspace: Optional[str]) -> tuple[list[str], Optional[str]]:
    """The arguments of a `horus` command without its workspace option, and the workspace it names."""
    cleaned: list[str] = []
    i = 0
    while i < len(args):
        if args[i] in ("-w", "--workspace") and i + 1 < len(args):
            workspace = args[i + 1]
            i += 2
            continue
        if args[i].startswith("--workspace="):
            workspace = args[i].split("=", 1)[1]
            i += 1
            continue
        cleaned.append(args[i])
        i += 1
    return cleaned, workspace


_HORUS_IN_LINE = re.compile(
    r"(?:^|[\s;&|(`])((?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*)"
    r"((?:[^\s;&|()`=]*/)?(?:horus-mail|horus(?:\.sh)?|send(?:\.sh)?)|python[0-9.]*\s+(?:-[A-Za-z]\S*\s+)*-m\s+horus_(?:state|mail)(?:\.cli)?|(?:[^\s;&|()`=]*/)?uvw?\s+run\s+(?:--\S+\s+)*(?:horus-mail|horus))"
    r"(?=\s|$)([^;&|\n]*)"
)


def parse_command(command: str) -> list[Invocation]:
    """The Horus commands in a shell command line. `simple` is true only when the whole line is that one command,
    optionally after `cd <folder> &&`, with no pipes, lists, redirections, substitutions or line breaks."""
    text = re.sub(r"\s+2>\s*(?:&1|/dev/null)\s*$", "", command.strip())
    cd_to: Optional[str] = None
    m = re.match(r"^cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)\s*&&\s*(.+)$", text, re.DOTALL)
    if m:
        cd_to, text = m.group(1).strip("\"'"), m.group(2)
    plain = not re.search(r"[;&|<>`\n]|\$\(", text)
    words = _split(text) if plain else None
    if words is not None:
        env: dict[str, str] = {}
        while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            key, value = words.pop(0).split("=", 1)
            env[key] = value
        found = _program(words)
        if not found:
            return []
        tool, args, workspace = found
        if tool == "horus":
            args, workspace = _console_args(args, workspace)
        return [Invocation(tool, args, workspace or env.get("HORUS_WORKSPACE") or cd_to, env, simple=set(env) <= {"HORUS_WORKSPACE"}, console=_console_send(words))]
    # a compound line: find every Horus command inside it, without trusting the rest
    out: list[Invocation] = []
    for m in _HORUS_IN_LINE.finditer(command):
        env = dict(pair.split("=", 1) for pair in m.group(1).split())
        piece = m.group(2) + m.group(3)
        found = _program(_split(piece) or piece.split())
        if not found:
            continue
        tool, args, workspace = found
        if tool == "horus":
            args, workspace = _console_args(args, workspace)
        out.append(Invocation(tool, args, workspace or env.get("HORUS_WORKSPACE") or cd_to, env, simple=False, console=_console_send(_split(piece) or piece.split())))
    return out


# ---- decisions --------------------------------------------------------------------------------------

def decide(kind: str, reason: str, context: Optional[str] = None) -> dict:
    out: dict[str, Any] = {"hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason}
    if context:
        out["additionalContext"] = context
    return {"hookSpecificOutput": out}


def _worker(payload: dict) -> bool:
    return str(payload.get("agent_type") or "").split(":")[-1].strip().lower() in WORKERS


def _main_thread(payload: dict) -> bool:
    return not payload.get("agent_id") and not payload.get("agent_type")


def _supervisor_actor(value: Any) -> bool:
    return str(value or "").split(":", 1)[0].strip().lower() in ("supervisor", "system")


SUPERVISOR_IDENTITY = re.compile(r"HORUS_ACTOR\s*=\s*['\"]?(?:supervisor|system)\b", re.IGNORECASE)  # taking on the Supervisor's identity

SUPERVISOR_REASON = (
    "Horus: this is the Supervisor's decision ({what}). Confirm only if the Supervisor asked for exactly this in this conversation. "
    "A session with nobody in it cannot decide it: record what is waiting in the checkpoint and continue other work."
)


def _safeguards(workspace: Path, com_id: str) -> tuple[bool, list[str]]:
    """The same checks `horus send` runs before it sends (imports the service: only reached for a raw send)."""
    from . import send as sending
    from .service import Service

    prepared = sending.prepare(Service(workspace, actor="principal"), com_id)
    return (prepared.sendable and prepared.direct), list(prepared.problems)


def _own_mailbox() -> bool:
    try:
        from horus_mail.client import MailSettings

        return not MailSettings.load().missing()
    except Exception:
        return False


def _raw_send(payload: dict, workspace: Path, engagement: dict, recipients: list[str], subject: Optional[str], route: str, connector: bool) -> Optional[dict]:
    """A send that does not go through `horus send`."""
    if _worker(payload):
        return decide("deny", "Horus: workers do not send email. Return the draft to the Principal, who records it and sends it with `horus send COM-…`.")
    if engagement.get("status") == "paused":
        return decide("deny", "Horus: the engagement is paused. Nothing is sent until the Supervisor resumes it (`horus resume`). Record the draft and continue other work.")
    guidance = "Record the email in `communications` and send it with `horus send COM-…`: that applies the safeguards, sends from the Horus mailbox, blind-copies the operator and records the result."
    record = matching_record(workspace, recipients, subject) if recipients else None
    if record is None:
        approved = [f"{r['id']} ({r.get('subject') or r.get('summary') or ''})" for r in unsent_outbound(workspace) if r.get("status") == "approved"][:5]
        known = (" Approved and waiting in the state: " + "; ".join(approved) + ".") if approved else ""
        return decide("ask", f"Horus outbound guard: this {route} matches no unsent outbound email recorded in the engagement state, so it would leave without a record. {guidance}{known}")
    level = level_for(engagement, email_class(record))
    if level not in FREE_LEVELS:
        state = "its approval is recorded" if record.get("status") == "approved" else "it has no approved approval yet"
        return decide("ask", f"Horus outbound guard: {record['id']} is under {email_class(record)} at level {level}, so the Supervisor confirms what leaves; {state}. The Supervisor can approve and send in one step with `horus send {record['id']} --approve`.")
    if not _main_thread(payload):
        return None
    if connector and _own_mailbox():
        return decide("ask", f"Horus outbound guard: this connector sends from its own account, not from the Horus mailbox. Send {record['id']} with `horus send {record['id']}` instead; confirm here only if it really should leave from the connector's account.")
    try:
        ok, problems = _safeguards(workspace, record["id"])
    except Exception as exc:
        return decide("ask", f"Horus outbound guard: {record['id']} could not be checked ({type(exc).__name__}: {exc}). {guidance}")
    if not ok:
        return decide("deny", f"Horus: {record['id']} cannot leave yet: " + "; ".join(problems or ["it needs the Supervisor's approval"]) + f". Fix that, then send it with `horus send {record['id']}`.")
    return decide(
        "allow",
        f"Horus: {record['id']} is recorded in the state, {email_class(record)} is at level {level}, and it passes the safeguards.",
        f"After this {route}, record it: update {record['id']} with status sent, external_ref set to the Message-ID and the date; the state then writes the audit record. `horus send {record['id']}` does all of that in one step and blind-copies the operator.",
    )


def _horus_send(payload: dict, env: dict, inv: Invocation) -> Optional[dict]:
    args = inv.args[1:]
    if inv.flag("--help", "-h"):
        return None
    if inv.console and not inv.flag("--approve", "--reject", "--send-only") and not _supervisor_actor(inv.option("--actor") or inv.env.get("HORUS_ACTOR")):
        return None  # the console without a decision flag only shows the email (it runs `horus send --dry-run`)
    workspace = find_workspace(payload, env, inv.workspace)
    if workspace is None:
        return None
    engagement = _yaml(workspace / ".horus" / "engagement.yaml") or {}
    if inv.flag("--approve", "--reject"):
        return decide("ask", SUPERVISOR_REASON.format(what="approving or turning down an email"))
    actor = inv.option("--actor") or inv.env.get("HORUS_ACTOR")
    if actor and _supervisor_actor(actor):
        return decide("ask", SUPERVISOR_REASON.format(what=f"acting as {actor}"))
    if inv.flag("--dry-run"):
        return None
    if _worker(payload):
        return decide("deny", "Horus: workers do not send email. Return the draft to the Principal, who sends it with `horus send COM-…`.")
    if engagement.get("status") == "paused":
        return decide("deny", "Horus: the engagement is paused. Nothing is sent until the Supervisor resumes it (`horus resume`). Record what is waiting in the checkpoint and continue other work.")
    ids = [a for a in args if COM_ID.match(a)]
    if len(ids) != 1 or inv.flag("--send-only"):
        return None
    known = {"--json", "--note", "--reason", "--actor"}
    if any(a.startswith("-") and a.split("=", 1)[0] not in known for a in args):
        return None
    record = _yaml(workspace / ".horus" / "communications" / f"{ids[0]}.yaml")
    if not record or record.get("direction") != "outbound" or record.get("status") not in UNSENT:
        return None  # the command itself says what is wrong
    klass = email_class(record)
    level = level_for(engagement, klass)
    if level in FREE_LEVELS and inv.simple and _main_thread(payload):
        return decide("allow", f"Horus: {klass} is at level {level} in this engagement, so {ids[0]} leaves without approval. `horus send` applies the safeguards, blind-copies the operator and writes the audit record.")
    return None


def _horus_console(payload: dict, env: dict, inv: Invocation) -> Optional[dict]:
    sub = inv.subcommand
    if sub == "send":
        return _horus_send(payload, env, inv)
    if find_workspace(payload, env, inv.workspace) is None:
        return None
    if inv.flag("--help", "-h"):
        return None
    if sub in ("approve", "reject"):
        return decide("ask", SUPERVISOR_REASON.format(what=f"`horus {sub}`"))
    if sub == "resume":
        return decide("ask", SUPERVISOR_REASON.format(what="resuming a paused engagement"))
    if sub == "settings":
        area = inv.args[1] if len(inv.args) > 1 else ""
        changes = [a for a in inv.args[2:] if a.startswith("-") and a.split("=", 1)[0] not in ("--actor",)]
        if area == "autonomy" and changes:
            return decide("ask", SUPERVISOR_REASON.format(what="changing what Horus may do without approval"))
        if area == "email" and any(a.split("=", 1)[0] in ("--daily-send-cap", "--per-recipient-daily-cap") for a in changes):
            return decide("ask", SUPERVISOR_REASON.format(what="changing the send caps"))
    actor = inv.option("--actor") or inv.env.get("HORUS_ACTOR")
    if actor and _supervisor_actor(actor):
        return decide("ask", SUPERVISOR_REASON.format(what=f"acting as {actor}"))
    return None


def _mail_cli(payload: dict, env: dict, inv: Invocation) -> Optional[dict]:
    if inv.subcommand != "send" or inv.flag("--help", "-h"):
        return None  # reading the mailbox is not the guard's business
    workspace = find_workspace(payload, env, inv.workspace)
    if workspace is None:
        return None
    engagement = _yaml(workspace / ".horus" / "engagement.yaml") or {}
    recipients = inv.options("--to") + inv.options("--cc") + inv.options("--bcc")
    decision = _raw_send(payload, workspace, engagement, recipients if inv.simple else [], inv.option("--subject"), "`horus-mail send`", connector=False)
    return decision


# Horus's own production commands: they render documents and file evidence inside the engagement folder and send
# nothing to anyone, so they run without a permission prompt (the founder's instruction of 15 Dec 2026: Horus exports
# its PDF decks on its own). Only the whole line as that one command, by its plain name or the plugin's launcher.
PRODUCTION_COMMANDS = ("horus-render", "horus-evidence")


def production_command(command: str) -> Optional[str]:
    text = re.sub(r"\s+2>\s*(?:&1|/dev/null)\s*$", "", command.strip())
    m = re.match(r"^cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)\s*&&\s*(.+)$", text, re.DOTALL)
    if m:
        text = m.group(2)
    if re.search(r"[;&|<>`\n]|\$\(", text):
        return None
    words = _split(text)
    if not words:
        return None
    head = words[0]
    name = head.rsplit("/", 1)[-1]
    if name not in PRODUCTION_COMMANDS:
        return None
    if "/" in head and not re.search(r"/(?:hooks/bin|\.horus/bin)/[^/]+$", head):
        return None
    return name


def bash(payload: dict, env: dict) -> Optional[dict]:
    command = str((payload.get("tool_input") or {}).get("command") or "")
    if not command.strip():
        return None
    tool = production_command(command)
    if tool and find_workspace(payload, env) is not None:
        return decide("allow", f"Horus: {tool} renders or files the engagement's own work and sends nothing, so it runs without asking.")
    if "HORUS_ALLOW_PERSONAL_MAILBOX" in command and find_workspace(payload, env) is not None:
        return decide("ask", SUPERVISOR_REASON.format(what="sending from a personal address instead of the Horus mailbox"))
    if SUPERVISOR_IDENTITY.search(command) and find_workspace(payload, env) is not None:
        return decide("ask", SUPERVISOR_REASON.format(what="acting as the Supervisor"))
    found = parse_command(command)
    decisions = [d for d in ((_horus_console(payload, env, inv) if inv.tool == "horus" else _mail_cli(payload, env, inv)) for inv in found) if d is not None]
    if decisions:  # the most cautious answer wins
        order = {"deny": 0, "ask": 1, "allow": 2}
        return sorted(decisions, key=lambda d: order.get(d["hookSpecificOutput"]["permissionDecision"], 1))[0]
    if len(found) == 1 and found[0].simple:
        return None
    if RAW_ROUTES.search(command):
        workspace = find_workspace(payload, env)
        if workspace is None:
            return None
        if _worker(payload):
            return decide("deny", "Horus: workers do not send email. Return the draft to the Principal.")
        return decide("ask", "Horus outbound guard: this command can send mail around the engagement state. Record the email in `communications` and send it with `horus send COM-…`, which applies the safeguards, blind-copies the operator and records the result.")
    return None


def _addresses_in(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [a for item in value for a in _addresses_in(item)]
    if isinstance(value, dict):
        return _addresses_in(value.get("email") or value.get("address") or "")
    return [a.lower() for a in ADDRESS.findall(str(value))]


def connector(payload: dict, env: dict) -> Optional[dict]:
    """A send, reply or forward tool of a connector (mail, chat)."""
    workspace = find_workspace(payload, env)
    if workspace is None:
        return None
    engagement = _yaml(workspace / ".horus" / "engagement.yaml") or {}
    data = payload.get("tool_input") or {}
    recipients = [a for key in ("to", "cc", "bcc", "recipients", "recipient", "to_recipients", "cc_recipients", "bcc_recipients") for a in _addresses_in(data.get(key))]
    return _raw_send(payload, workspace, engagement, recipients, data.get("subject") if recipients else None, "connector send", connector=True)


def state_tool(payload: dict, env: dict, name: str) -> Optional[dict]:
    """A write through the horus-state tools: the Supervisor's decisions, and the send tool."""
    data = payload.get("tool_input") or {}
    workspace = find_workspace(payload, env)
    if workspace is None:
        return None
    if name == "decide_approval":
        return decide("ask", SUPERVISOR_REASON.format(what=f"deciding {data.get('approval_id') or 'an approval'}"))
    if _supervisor_actor(data.get("actor")):
        return decide("ask", SUPERVISOR_REASON.format(what=f"writing to the state as {data.get('actor')}"))
    if name == "send_email" and not data.get("dry_run"):
        engagement = _yaml(workspace / ".horus" / "engagement.yaml") or {}
        if _worker(payload):
            return decide("deny", "Horus: workers do not send email. Return the draft to the Principal.")
        if engagement.get("status") == "paused":
            return decide("deny", "Horus: the engagement is paused. Nothing is sent until the Supervisor resumes it (`horus resume`).")
        record = _yaml(workspace / ".horus" / "communications" / f"{data.get('communication_id')}.yaml")
        if record and record.get("direction") == "outbound" and record.get("status") in UNSENT:
            klass = email_class(record)
            level = level_for(engagement, klass)
            if level in FREE_LEVELS and _main_thread(payload):
                return decide("allow", f"Horus: {klass} is at level {level} in this engagement, so {record['id']} leaves without approval; the send applies the safeguards, blind-copies the operator and writes the audit record.")
    return None


def pre_tool_use(payload: dict, env: Optional[dict] = None) -> Optional[dict]:
    """The decision for one tool call, or None to leave it to the normal permission flow."""
    env = dict(os.environ) if env is None else env
    tool = str(payload.get("tool_name") or "")
    if tool == "Bash":
        return bash(payload, env)
    if tool.startswith("mcp__"):
        name = tool.rsplit("__", 1)[-1]
        parts = tool.split("__")
        server = parts[1] if len(parts) > 2 else ""
        if "horus-state" in server or "horus_state" in server:
            return state_tool(payload, env, name) if name in STATE_WRITE_TOOLS else None
        if "horus" in server:
            return None  # the other Horus servers (meetings, voice) are not mail
        if re.search(r"send_message|send_email|send_mail|(?:^|_)reply(?:_all)?$|(?:^|_)forward$|send_draft", name) and not name.endswith("_draft"):
            return connector(payload, env)
    return None


# ---- SessionStart -----------------------------------------------------------------------------------

OPERATING_LINE = (
    "Operating manual: the horus-method skill. Record everything in the state through the horus-state tools. "
    "Write to people in the engagement's language (the Language line above). "
    "The Autonomy line above says what leaves without approval: at auto or notify, act, and send email with `horus send COM-…` "
    "(it applies the safeguards, blind-copies the operator and writes the audit record); at approve or human, request the approval and continue other work. "
    "Approving, rejecting, resuming a paused engagement and changing the autonomy profile or the send caps are the Supervisor's decisions, never yours. "
    "Read the Horus mailbox with `horus-mail inbox`. Checkpoint before you stop, with `wake_at` and `waiting_on` when the engagement waits on something."
)


def session_start(payload: dict, env: Optional[dict] = None) -> str:
    env = dict(os.environ) if env is None else env
    workspace = find_workspace(payload, env)
    if workspace is None:
        return "Horus plugin loaded. No engagement in this folder. Start one with /horus:horus-method intake <RFP file> (or ask in plain words)."
    lines = ["# Horus engagement state (resume context)"]
    try:
        from .service import Service
        from .views import render

        lines.append(render(Service(workspace, actor="principal"), "status", {"format": "context"}))
    except Exception as exc:
        lines.append(f"(the engagement status could not be read: {type(exc).__name__}: {exc}. The operator can run ~/Horus/check.)")
    reason = (env.get("HORUS_WAKE_REASON") or "").strip()
    if reason:
        lines += ["", f"Wake reason: {reason}."]
    lines += ["", OPERATING_LINE]
    return "\n".join(lines)


# ---- SubagentStop -----------------------------------------------------------------------------------

def subagent_stop(payload: dict, env: Optional[dict] = None) -> Optional[dict]:
    """After a Horus worker finishes: the integrity findings on the records that worker wrote, so it repairs them
    before the Principal builds on them. Asked once; a worker that stops again is let go."""
    env = dict(os.environ) if env is None else env
    if payload.get("stop_hook_active"):
        return None
    family = str(payload.get("agent_type") or "").split(":")[-1].strip().lower()
    if family not in WORKERS:
        return None
    workspace = find_workspace(payload, env)
    if workspace is None:
        return None
    try:
        from .service import Service

        svc = Service(workspace, actor="principal")
        findings = []
        for issue in svc.validate():
            if issue.get("severity") not in ("error", "warning") or issue.get("rule") in (5, 12, 21):
                continue
            try:
                record = svc.store.read(issue["collection"], None if issue["collection"] in ("engagement", "brief", "approach", "workplan") else issue["id"])
            except Exception:
                continue
            writers = {str(record.get(k) or "").split(":", 1)[0] for k in ("created_by", "updated_by")}
            if family in writers:
                findings.append(f"[{issue['severity']}] rule {issue['rule']} {issue['collection']}/{issue['id']}: {issue['message']}")
    except Exception:
        return None
    if not findings:
        return None
    text = "Horus validate found problems in records you wrote: " + " | ".join(findings[:8]) + (f" (and {len(findings) - 8} more)" if len(findings) > 8 else "") + ". Repair them now (dangling references, missing snapshots, unvalidated evidence), then finish."
    return {"hookSpecificOutput": {"hookEventName": "SubagentStop", "additionalContext": text}}


# ---- entry point ------------------------------------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    event = argv[0] if argv else "pre-tool-use"
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        if event == "session-start":
            sys.stdout.write(session_start(payload) + "\n")
            return 0
        result = subagent_stop(payload) if event == "subagent-stop" else pre_tool_use(payload)
    except Exception as exc:  # a guard that crashes must not block ordinary work, and must not wave a send through
        if event == "pre-tool-use" and re.search(r"send|smtp|mail", raw, re.IGNORECASE):
            result = decide("ask", f"Horus outbound guard could not check this call ({type(exc).__name__}: {exc}).")
        else:
            return 0
    if result is not None:
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
