#!/bin/sh
# PreToolUse: the outbound guard. It runs before shell commands, connector send tools and writes to the engagement state.
#
# It consults the engagement's autonomy level for the action class:
#   auto or notify    `horus send COM-…` goes through without a prompt (the command applies the safeguards, blind-copies
#                     the operator and writes the audit record). A send that goes around the state record is still stopped.
#   approve or human  a person confirms what leaves, as before.
# The Supervisor's decisions (approve, reject, resume, autonomy and cap changes) always ask a person.
# Outside an engagement folder, and for every ordinary command, it says nothing and costs a few milliseconds.
# The decisions themselves are in backend/src/horus_state/guard.py.
INPUT="$(cat)"
case "$INPUT" in
  *'"tool_name":"mcp__'*horus-state__*|*'"tool_name": "mcp__'*horus-state__*)
    # a write to the state: only the Supervisor's decisions and the send tool need a look
    case "$INPUT" in
      *decide_approval*|*send_email*|*'"actor":"supervisor'*|*'"actor": "supervisor'*|*'"actor":"system'*|*'"actor": "system'*) ;;
      *) exit 0 ;;
    esac ;;
  *horus*|*Horus/send*|*send.sh*|*HORUS_ACTOR*|*HORUS_ALLOW_PERSONAL_MAILBOX*|*sendmail*|*smtp*|*mailx*|*swaks*|*mutt*|*'mail -s'*|*send_message*|*send_mail*|*send_email*|*send_draft*|*__reply*|*__forward*) ;;
  *) exit 0 ;;
esac
. "$(dirname "$0")/_env.sh"
OUT=""
if PY="$(horus_python)"; then
  OUT="$(printf '%s' "$INPUT" | "$PY" -P -X utf8 -m horus_state.guard pre-tool-use 2>/dev/null)" && { [ -n "$OUT" ] && printf '%s\n' "$OUT"; exit 0; }
fi
# The backend could not answer. Inside an engagement, a call that sends is still shown to a person.
WORKSPACE="${HORUS_WORKSPACE:-${CLAUDE_PROJECT_DIR:-$PWD}}"
[ -f "$WORKSPACE/.horus/engagement.yaml" ] || exit 0
case "$INPUT" in
  *'horus send'*|*'horus-mail send'*|*send_message*|*send_mail*|*send_email*|*__reply*|*__forward*|*sendmail*|*smtp*)
    printf '%s\n' '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "Horus outbound guard: the Horus backend could not be reached to check this send (the operator can run ~/Horus/check). Confirm only if this message should leave."}}' ;;
esac
exit 0
