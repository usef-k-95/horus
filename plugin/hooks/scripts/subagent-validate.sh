#!/bin/sh
# SubagentStop: when a Horus worker (researcher, analyst, producer, interviewer) finishes, give it the integrity
# findings on the records it wrote, once, so it repairs them before the Principal builds on them.
# Other agents, a second stop, and folders without an engagement cost nothing.
INPUT="$(cat 2>/dev/null)"
case "$INPUT" in *'"stop_hook_active":true'*|*'"stop_hook_active": true'*) exit 0 ;; esac
case "$INPUT" in *researcher*|*analyst*|*producer*|*interviewer*) ;; *) exit 0 ;; esac
WORKSPACE="${HORUS_WORKSPACE:-${CLAUDE_PROJECT_DIR:-$PWD}}"
[ -f "$WORKSPACE/.horus/engagement.yaml" ] || exit 0
. "$(dirname "$0")/_env.sh"
PY="$(horus_python)" || exit 0
printf '%s' "$INPUT" | HORUS_WORKSPACE="$WORKSPACE" "$PY" -P -X utf8 -m horus_state.guard subagent-stop 2>/dev/null
exit 0
