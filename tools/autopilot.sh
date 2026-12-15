#!/bin/sh
# The autopilot keeps Horus working on an engagement while it waits for the client: new email, meetings that are
# due, follow-ups it set for itself, unfinished work. It only ever touches engagements you have switched on.
# The watcher (~/Horus/intake on) makes a pass every two minutes; the commands below look at it and steer it.
# Usage: ~/Horus/autopilot status [CODE] | on [CODE] | off [CODE] | pause | resume | run [CODE] | stop [CODE] | log [CODE] | budget [CODE] | mail
. "$(dirname "$0")/_common.sh"
run() { ( cd "$BACKEND" && ./uvw run --no-sync horus-intake autopilot "$@" ); }
cmd="${1:-status}"; [ $# -gt 0 ] && shift
case "$cmd" in
  status|on|off|pause|resume|run|stop|log|budget|mail) run "$cmd" "$@";;
  help|-h|--help) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//';;
  *) say "Usage: ~/Horus/autopilot status | on | off | pause | resume | run | stop | log | budget | mail  (a code can follow; without one you are asked which engagement)"; exit 2;;
esac
