#!/bin/sh
# The Supervisor's console for one email of an engagement, with no Horus session open.
# Under the default autonomy profile Horus sends its emails itself (from the Horus mailbox, with a blind copy to you);
# this command is for the emails that wait for you, and for looking at any email before it leaves.
#
#   ~/Horus/send COM-…                           shows the email exactly as it would leave (sender, recipients, blind
#                                                copy, subject, thread, attachments, text) and what blocks it, if
#                                                anything. Nothing is sent.
#   ~/Horus/send COM-… --approve                 you approve it: it is sent now and marked sent (add --note "…")
#   ~/Horus/send COM-… --send-only               an email you already approved with ~/Horus/horus approve: send it now
#   ~/Horus/send COM-… --reject --reason "…"     turn it down; the draft goes back to Horus
#
# COM-… stands for the email's record number as Horus reports it (~/Horus/horus approvals lists the emails waiting
# for you). From any folder, put the engagement code (its folder name in ~/Horus/engagements) first.
. "$(dirname "$0")/_common.sh"
if [ -n "$1" ] && [ -d "$ENGAGEMENTS/$1/.horus" ]; then export HORUS_WORKSPACE="$ENGAGEMENTS/$1"; shift; fi
case "$1" in
  COM-*) ;;
  ""|-h|--help) awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; exit 0 ;;
  *) die "the first word after the command must be the email's record number (it starts with COM-), or the engagement code followed by it." ;;
esac
id="$1"; shift
decides=""
for arg in "$@"; do
  case "$arg" in --approve|--send-only|--reject|--dry-run|--json) decides=1 ;; esac
done
if [ -n "$decides" ]; then exec sh "$(dirname "$0")/horus.sh" send "$id" "$@"; fi
# no decision given: show the email and send nothing
sh "$(dirname "$0")/horus.sh" send "$id" --dry-run "$@" || exit $?
printf '\n%s\n' "Nothing was sent. To approve it and send it now, run the same command with --approve at the end."
