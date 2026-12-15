#!/bin/sh
# The meeting voice. Horus joins Google Meet and Zoom calls through a Recall.ai meeting bot and speaks through its own
# voice service on this Mac: ElevenLabs hears and speaks, Claude (Anthropic) answers in the conversation. This asks for
# each key and choice in plain language; keys are typed hidden and nothing is shown back. Each key is checked with its
# service as soon as it is pasted (a free, read-only request), and a refused one is asked for again, so a wrong paste
# never replaces a working key. A voice chosen from the ElevenLabs voice library is added to the account once.
# Everything is stored only in backend/.env on this Mac (readable only by you). Press Enter to keep a value that is
# already set. At the end a short voice self-test runs; meetings switch to the voice only when it and the checks pass.
# You can run this again at any time.
. "$(dirname "$0")/_common.sh"
[ -t 0 ] || die "this command asks you questions, so it must run in the Terminal panel. Click into the Terminal panel and type the command there."
[ -x "$BACKEND/uvw" ] || die "the backend is not set up yet. Run ~/Horus/setup first."
[ -f "$ENV_FILE" ] || { cp "$BACKEND/.env.example" "$ENV_FILE"; chmod 600 "$ENV_FILE"; }
trap 'stty echo 2>/dev/null' EXIT
trap 'stty echo 2>/dev/null; printf "\n"; exit 130' INT TERM

VENV_PY="${UV_PROJECT_ENVIRONMENT:-$HOME/Library/Caches/horus/backend-venv}/bin/python"
current() { grep "^$1=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2-; }
voice() { ( cd "$BACKEND" && ./uvw run --no-sync python -m horus_voice "$@" ); }
read_line() { # read_line "question" [secret]: the answer, with spaces around it removed, in $answer
  printf '%s: ' "$1"
  if [ "$2" = "secret" ]; then stty -echo; read -r answer; stty echo; printf '\n'; else read -r answer; fi
  answer="$(printf '%s' "$answer" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
}
verify() { printf '%s\n' "$2" | voice verify-key "$1" 2>/dev/null; }  # verify SERVICE VALUE: the key on standard input, never in the arguments
ask_key() { # ask_key KEY "question" [optional] [service]: typed hidden; a service's key is checked with it before it is saved
  key="$1"; question="$2"; optional="$3"; service="$4"; held="$(current "$1")"; hint=""; empty=0
  if [ -n "$held" ] && [ -n "$service" ]; then
    verdict="$(verify "$service" "$held")"; rc=$?
    case "$rc" in
      0) hint=" (already set and accepted; press Enter to keep it)";;
      3) hint=" (the key set now is refused, so paste a new one)"; held="";;
      *) hint=" (already set, press Enter to keep it)";;
    esac
  elif [ -n "$held" ]; then hint=" (already set, press Enter to keep it)"
  elif [ -n "$optional" ]; then hint=" (press Enter to skip)"; fi
  while :; do
    read_line "$question$hint" secret
    value="$(printf '%s' "$answer" | tr -d '[:space:]')"
    if [ -z "$value" ]; then
      if [ -n "$held" ] || [ -n "$optional" ]; then return 0; fi
      if [ "$empty" = 0 ]; then empty=1; warn "nothing was pasted. Paste the key (Command+V) and press Enter, or press Enter again to leave it for later."; continue; fi
      warn "left for later. Meetings with the voice need it: run this again when you have it."; return 0
    fi
    if printf '%s' "$value" | LC_ALL=C grep -q '[[:cntrl:]]'; then
      warn "that has arrow-key or other key codes in it, so it is not the key. Paste only the key (Command+V) and press Enter: nothing shows while you paste, and the arrow keys do not work here."
      continue
    fi
    case "$value" in *=*|*\"*|*\'*|*\\*) warn "that does not look like a key (it has = , quotes or a backslash in it). Paste only the key itself."; continue;; esac
    if [ "${#value}" -lt 16 ]; then warn "that is too short to be a key (${#value} characters). Paste the whole key."; continue; fi
    if [ -n "$service" ]; then
      verdict="$(verify "$service" "$value")"; rc=$?
      case "$rc" in
        0) set_env "$key" "$value"; ok "${verdict}; saved"; return 0;;
        3) warn "${verdict:-the service refused it}. Nothing was saved: paste the key again, or press Enter to leave it for now."; empty=1; continue;;
        *) set_env "$key" "$value"; warn "saved, but ${verdict:-it could not be checked now}; the check at the end tries again."; return 0;;
      esac
    fi
    set_env "$key" "$value"; ok "saved"; return 0
  done
}
ready_voice() { # ready_voice KEY: the chosen voice made usable (a voice from the voice library is added to the ElevenLabs account once)
  vid="$(current "$1")"
  { [ -n "$vid" ] && [ -n "$(current ELEVENLABS_API_KEY)" ]; } || return 0
  words="$(voice add-voice "$vid" 2>/dev/null)"; rc=$?
  said="$(printf '%s\n' "$words" | grep -v '^VOICE_ID=' | tail -1)"
  if [ "$rc" = 0 ]; then
    now="$(printf '%s\n' "$words" | sed -n 's/^VOICE_ID=//p' | tail -1)"
    [ -z "$now" ] || [ "$now" = "$vid" ] || set_env "$1" "$now"
    ok "$said"
  else
    warn "${said:-the voice could not be checked now}"
  fi
}
ask_voice() { # ask_voice KEY "question" default-id: a number from the list above, or a voice id
  key="$1"; question="$2"; default="$3"; cur="$(current "$key")"
  if [ -n "$cur" ]; then hint=" (now $cur; press Enter to keep it)"; else hint=" (press Enter for 1)"; fi
  while :; do
    read_line "$question$hint"
    case "$answer" in
      "") [ -n "$cur" ] || set_env "$key" "$default"; return 0;;
      1) choice="$default";;
      2) choice="$4";;
      3) choice="$5";;
      *) choice="$answer";;
    esac
    if [ -z "$choice" ] || ! printf '%s' "$choice" | grep -Eq '^[A-Za-z0-9]{20}$'; then
      warn "that is not one of the numbers above or a voice id (20 letters and digits, from ElevenLabs, Voices, the voice, Copy voice ID)."
      continue
    fi
    set_env "$key" "$choice"; ok "saved"; return 0
  done
}

say "The meeting voice. You will be asked nine things. Keys are typed hidden: nothing shows while you paste one (Command+V),
   so just press Enter after pasting. Each key is checked with its service at once. If a site's copy button does
   nothing, highlight the key itself and press Command+C."

say "1. The Recall.ai region. Recall.ai sends the bot that joins the meeting for Horus. Your Recall.ai account lives in
   one region, and its key works only there: the region is the first part of the address of your Recall.ai dashboard,
   for example eu-central-1 in eu-central-1.recall.ai. If you have no account yet, create it in eu-central-1
   (Frankfurt), the region closest to Egypt.
   1  us-west-2     2  us-east-1     3  eu-central-1     4  ap-northeast-1"
cur="$(current RECALL_REGION)"
while :; do
  read_line "   Region ($( [ -n "$cur" ] && printf 'now %s; press Enter to keep it' "$cur" || printf 'press Enter for 3, eu-central-1' ))"
  case "$answer" in
    "") [ -n "$cur" ] || set_env RECALL_REGION eu-central-1; break;;
    1|us-west-2) set_env RECALL_REGION us-west-2; break;;
    2|us-east-1) set_env RECALL_REGION us-east-1; break;;
    3|eu-central-1) set_env RECALL_REGION eu-central-1; break;;
    4|ap-northeast-1) set_env RECALL_REGION ap-northeast-1; break;;
    *) warn "type 1, 2, 3 or 4.";;
  esac
done

say "2. The Recall.ai key. In the Recall.ai dashboard, open Developers, API Keys & Secrets, click New API Key and copy
   the key itself (it is shown once, right after you create it). Recall.ai charges for the time its bot spends in
   meetings, so the account needs a payment method."
ask_key RECALL_API_KEY "   Recall.ai key" "" recall

say "3. The Anthropic key, for Claude, which answers in the conversation. In the Claude Console (platform.claude.com),
   open API keys and click Create key; when it asks where your code runs, choose Somewhere else (an API key). Copy
   the key (it starts with sk-ant-). The account needs credit."
ask_key ANTHROPIC_API_KEY "   Anthropic key" "" anthropic

say "4. The ElevenLabs key, for hearing and speaking. In ElevenLabs, open your profile menu, API keys, create a key with
   access to text to speech, speech to text, voices and user, and copy it. The voices below need a paid plan
   (Starter or above): the free plan cannot use voices from the voice library."
ask_key ELEVENLABS_API_KEY "   ElevenLabs key" "" elevenlabs

say "5. The Arabic voice: how Horus sounds in Egyptian Arabic, its default language. Three Egyptian Arabic voices from
   the ElevenLabs voice library were tried for Horus; listen to them in ElevenLabs (Voices, Voice library, search by
   name) and pick one, or paste the id of another voice. The one you pick is added to your ElevenLabs voices.
   1  Abdullah     2  Hazem     3  Mr. Momen"
ask_voice ELEVENLABS_VOICE_ID_AR "   Arabic voice" ocqVw6LVSdCxCra4XhMH EGYKu1CV0vikeTYK5zoc x6fvBLXv9YxzoVJQ0wp6
ready_voice ELEVENLABS_VOICE_ID_AR
[ -n "$(current ELEVENLABS_VOICE_ID)" ] || set_env ELEVENLABS_VOICE_ID "$(current ELEVENLABS_VOICE_ID_AR)"

say "6. The English voice, for engagements held in English.
   1  Daniel, one of the ElevenLabs standard voices"
ask_voice ELEVENLABS_VOICE_ID_EN "   English voice" onwK4e9ZLuTAKqWW03F9
ready_voice ELEVENLABS_VOICE_ID_EN

say "7. The public address. The meeting bot reaches the voice service on this Mac through the tunnel (ngrok). Turning
   it on now."
if sh "$(dirname "$0")/tunnel.sh"; then
  [ -n "$(current HORUS_VOICE_PUBLIC_URL)" ] && set_env HORUS_VOICE_PUBLIC_URL ""  # the tunnel's own address is used
else
  warn "the tunnel is not on, so the bot cannot reach Horus yet. Run ~/Horus/install-ngrok, then run this again: everything else is kept."
fi

dom="$(current NGROK_DOMAIN)"
if [ -n "$dom" ]; then
  say "8. Bot status updates (optional). The tunnel has a fixed address, so Recall.ai can tell Horus at once when the bot
   is admitted or leaves. In the Recall.ai dashboard open Webhooks, add an endpoint with this address:
     https://${dom#https://}/recall/webhook
   and the bot status events, then copy its signing secret (it starts with whsec_). Without it Horus reads the bot's
   status every few seconds instead, which also works."
  ask_key RECALL_WEBHOOK_SECRET "   Webhook signing secret" optional
else
  say "8. Bot status updates: Horus reads the bot's status every few seconds. Nothing to set (a Recall.ai webhook needs a
   fixed tunnel address, NGROK_DOMAIN, which is not set)."
fi

say "9. The MeetStream key (optional), for the previous meeting path, kept as a fallback when the voice cannot run."
ask_key MEETSTREAM_API_KEY "   MeetStream key" optional

if ! ( cd "$BACKEND" && ./uvw run --no-sync python -c 'import pipecat, aiortc' ) >/dev/null 2>&1; then
  say "The voice packages are not installed in the Horus environment yet."
  read_line "   Install them now? It takes a minute or two (press Enter for yes, or type no)"
  case "$answer" in
    n|N|no|No|NO) warn "not installed; the voice cannot run until they are.";;
    *) ( cd "$BACKEND" && ./uvw pip install --quiet --python "$VENV_PY" 'pipecat-ai[anthropic]==1.18.0' 'aiortc>=1.17,<2' ) && ok "installed" || warn "the installation failed; the lines above say why.";;
  esac
fi

say "Saved to backend/.env. Checking every key with its service (read-only requests: nothing is billed and no bot is sent):"
report="$(voice check --connect 2>&1)"; checked=$?
printf '%s\n' "$report" | grep -v '^Ready for a live meeting' | sed 's/^/  /'  # the verdict comes below, after the self-test
tested=1
if [ "$checked" -eq 0 ]; then
  say "The self-test: Horus hears two short test lines and answers them through ElevenLabs and Claude, without joining any
meeting. It takes about a minute and uses a few hundred characters of ElevenLabs and a little Anthropic credit."
  status_file="$CONFIG_DIR/voice-selftest.status"; rm -f "$status_file"
  { voice selftest --require-real 2>&1; echo "$?" > "$status_file"; } | sed 's/^/  /'
  [ "$(cat "$status_file" 2>/dev/null)" = "0" ] && tested=0
  rm -f "$status_file"
fi

provider="$(current HORUS_MEET_PROVIDER)"; [ -n "$provider" ] || provider="voice"
if [ "$checked" -eq 0 ] && [ "$tested" -eq 0 ]; then
  set_env HORUS_MEET_PROVIDER voice
  ok "the voice passed both checks: meetings now use it (HORUS_MEET_PROVIDER=voice)"
  say "Next: ~/Horus/test-meeting, to try the voice in a Google Meet you host."
  exit 0
fi
if [ "$provider" = voice ]; then
  warn "the voice did not pass the checks above, and meetings are set to use it: a meeting cannot start until the lines above are fixed. Run ~/Horus/configure-voice again once they are."
else
  warn "the voice did not pass the checks above, so meetings stay on the $provider path for now. Run ~/Horus/configure-voice again once the lines above are fixed."
fi
exit 1
