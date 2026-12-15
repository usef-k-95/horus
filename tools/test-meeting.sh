#!/bin/sh
# Live test of the meeting voice: sends Horus into a Google Meet or Zoom call that you host, for a short exchange.
# Horus asks to join, says it is an AI agent and asks whether it may record, holds a short conversation, then says
# goodbye and prints how long its replies took. Nothing is written to any engagement.
# Usage: ~/Horus/test-meeting                (asks you to paste the meeting link; the exchange is in Arabic)
#        ~/Horus/test-meeting --english      (the same exchange in English)
#        ~/Horus/test-meeting --present      (Horus also shares its screen and presents three sample slides)
#        ~/Horus/test-meeting --check        (only checks the link you paste; starts nothing)
#        ~/Horus/test-meeting --meetstream   (the earlier test, on the previous meeting path)
. "$(dirname "$0")/_common.sh"
TOOLS="$(cd "$(dirname "$0")" && pwd)"
check_only=""; language="ar"; path="voice"; link=""; present=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) check_only=1;;
    --english) language="en";;
    --meetstream) path="meetstream";;
    --present) present="--present";;
    -*) die "unknown option $1. Use --english, --present, --check or --meetstream, or nothing at all.";;
    *) link="$1";;
  esac
  shift
done
if [ -z "$link" ]; then
  [ -t 0 ] || die "run this in the Terminal panel, so that you can paste the meeting link when asked."
  printf 'Paste the link of the meeting you are in (copy it from the address bar or the invitation), then press Enter: '
  read -r link
  link="$(printf '%s' "$link" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  [ -n "$link" ] || die "no link was pasted."
fi
case "$link" in
  *abc-defg-hij*|*kqz-mprt-xyz*|*xxx-xxxx-xxx*|*PASTE-YOUR-LINK-HERE*) die "that is an example link from a guide, not a real meeting. Copy the link of your own meeting from the address bar and try again.";;
esac
case "$link" in
  https://*) ;;
  http://*) link="https://${link#http://}";;
  *) link="https://$link";;
esac
case "$link" in
  https://meet.google.com/*) printf '%s' "$link" | grep -Eq '^https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}' || die "that does not look like a complete Google Meet link: $link"; platform="meet";;
  https://*zoom.us/*) platform="zoom";;
  *) die "that does not look like a Google Meet or Zoom link: $link";;
esac
[ -n "$check_only" ] && { ok "the link looks valid"; exit 0; }
if pgrep -f 'horus-meet spike' >/dev/null 2>&1 || pgrep -f 'horus_voice meeting-test' >/dev/null 2>&1; then
  die "a live test is already running in another Terminal tab. Finish it there (say goodbye, or press Control+C), then run this again."
fi
cd "$BACKEND" || die "the backend folder is missing. Run ~/Horus/setup first."

if [ "$path" = meetstream ]; then
  if lsof -nP -iTCP:8765 -sTCP:LISTEN -t >/dev/null 2>&1; then die "another Horus meeting process is using port 8765. Close the session or Terminal tab that is running a meeting, then run this again."; fi
  sh "$TOOLS/tunnel.sh" >/dev/null || die "the tunnel did not start. Run ~/Horus/tunnel to see why."
  ./uvw run --no-sync horus-meet check-env >/dev/null 2>&1 || { ./uvw run --no-sync horus-meet check-env; die "not ready yet: the lines above say what is missing for the previous path."; }
  say "Sending Horus into the meeting on the previous path. Admit it when it asks to join, answer its questions, and say goodbye to end."
  exec ./uvw run --no-sync horus-meet spike "$link" --platform "$platform" --turns 3
fi

./uvw run --no-sync python -c 'import pipecat, aiortc' >/dev/null 2>&1 || die "the voice is not installed yet. Run ~/Horus/configure-voice first."
if lsof -nP -iTCP:8765 -sTCP:LISTEN -t >/dev/null 2>&1; then
  curl -s --max-time 2 http://127.0.0.1:8765/health | grep -q 'horus-voice' || die "another program is using port 8765, probably a meeting on the previous path. Close the session or Terminal tab that is running it, then run this again."
fi
sh "$TOOLS/tunnel.sh" >/dev/null || die "the tunnel did not start, so the meeting bot could not reach Horus. Run ~/Horus/tunnel to see why."
./uvw run --no-sync python -m horus_voice check >/dev/null 2>&1 || { ./uvw run --no-sync python -m horus_voice check; die "not ready yet: fill in what is missing with ~/Horus/configure-voice."; }
name="$(grep '^HORUS_BOT_NAME=' "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2-)"; [ -n "$name" ] || name="Horus AI (recording)"
if [ "$language" = en ]; then answer_hint="say yes"; else answer_hint="say yes, for example «أيوه، موافق»"; fi
if [ -n "$present" ]; then
  say "Sending Horus into the meeting. When it asks to join, admit '$name'. It says it is an AI agent and asks whether it
may record: $answer_hint. It then shares its screen and presents three sample slides; interrupt it with a question
whenever you like. After the last slide the shared screen shows a closing card and the conversation goes on. It says
goodbye by itself after six minutes; press Control+C to end sooner. At the end it prints how long its replies took."
else
  say "Sending Horus into the meeting. When it asks to join, admit '$name'. It says it is an AI agent and asks whether it
may record: $answer_hint. Then talk with it for a few minutes. It says goodbye by itself after four minutes; press
Control+C to end sooner. At the end it prints how long its replies took."
fi
exec ./uvw run --no-sync python -m horus_voice meeting-test "$link" --language "$language" --name "$name" $present
