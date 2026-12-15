#!/bin/sh
# SessionStart: put the Horus commands on the session's PATH and, when the folder is an engagement, inject the resume
# context: the language and its two registers, the autonomy profile, the mailbox, and where the work stands.
HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/_env.sh"
INPUT="$(cat 2>/dev/null)"
WORKSPACE="${HORUS_WORKSPACE:-${CLAUDE_PROJECT_DIR:-$PWD}}"
quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

# The session's shell environment: the commands by their plain names (horus, horus-mail, horus-render, horus-calendar,
# horus-meet, horus-voice, horus-evidence), the engagement folder, and who is acting. Horus acts as the Principal, never as a Supervisor.
if [ -n "$CLAUDE_ENV_FILE" ]; then
  {
    if ! command -v horus >/dev/null 2>&1 && [ -d "$HERE/../bin" ]; then printf 'export PATH=%s:"$PATH"\n' "$(quote "$(cd "$HERE/../bin" && pwd)")"; fi
    [ -n "$HORUS_ACTOR" ] || printf 'export HORUS_ACTOR=principal\n'
    if [ -z "$HORUS_WORKSPACE" ] && [ -f "$WORKSPACE/.horus/engagement.yaml" ]; then printf 'export HORUS_WORKSPACE=%s\n' "$(quote "$WORKSPACE")"; fi
  } >> "$CLAUDE_ENV_FILE" 2>/dev/null
fi

if [ ! -f "$WORKSPACE/.horus/engagement.yaml" ]; then
  echo "Horus plugin loaded. No engagement in this folder. Start one with /horus:horus-method intake <RFP file> (or ask in plain words)."
  exit 0
fi
if ! PY="$(horus_python)"; then
  echo "# Horus engagement state (resume context)"
  echo "(the Horus backend was not found on this machine: the operator runs ~/Horus/setup, then ~/Horus/check)"
  exit 0
fi
printf '%s' "$INPUT" | HORUS_WORKSPACE="$WORKSPACE" "$PY" -P -X utf8 -m horus_state.guard session-start 2>/dev/null || {
  echo "# Horus engagement state (resume context)"
  echo "(the engagement status could not be read: the operator can run ~/Horus/check)"
}
exit 0
