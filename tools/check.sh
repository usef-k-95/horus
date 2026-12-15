#!/bin/sh
# Any time: what is ready and what is missing. Each part says in plain words what works and what to do next. It reads
# the settings and signs in where it must; it changes nothing: no email is sent, no meeting is created, values of keys
# and passwords are never shown. A missing optional account (Zoom, the fallback meeting service) does not count as a
# problem. The last line says whether everything Horus needs is ready.
. "$(dirname "$0")/_common.sh"
[ -x "$BACKEND/uvw" ] || die "the backend is not set up yet. Run ~/Horus/setup first."
getv() { grep "^$1=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2-; }
backend() { ( cd "$BACKEND" && ./uvw run --no-sync "$@" 2>&1 ); }
indent() { sed 's/^/  /'; }
attention=""
needs() { attention="${attention:+$attention, }$1"; }

say "Horus readiness check"

say "Mailbox (the email Horus reads and sends):"
out="$(backend horus-mail check --connect)"; code=$?
printf '%s\n' "$out" | indent
case "$code" in
  0) ok "the Horus mailbox is ready" ;;
  2) warn "the mailbox is not set up yet: run ~/Horus/configure"; needs "mailbox" ;;
  3) warn "Google refused the sign-in: make a new app password and enter it with ~/Horus/configure"; needs "mailbox" ;;
  4) needs "mailbox (personal address)" ;;
  *) warn "the mailbox could not be checked (the lines above say why)"; needs "mailbox" ;;
esac

say "Language and autonomy:"
backend python - <<'PY' | indent
import os
from pathlib import Path

from horus_state.language import PRIMARY_DEFAULT, engagement_language
from horus_state.models.records import AutonomySettings
from horus_state.store import Store
from horus_state.views import EMAIL_CLASSES

NAMES = {"ar": "Arabic", "en": "English"}
default = AutonomySettings()
print(f"✓ new engagements work in {NAMES.get(PRIMARY_DEFAULT, PRIMARY_DEFAULT)}: formal Modern Standard Arabic in writing, educated Egyptian Arabic in meetings (English only when the client chooses it)")
print(f"✓ new engagements use the autonomy profile '{default.profile}': Horus sends email, schedules and leads meetings without asking, and you get a blind copy of every email")
root = Path(os.path.expanduser("~/Horus/engagements"))
for path in sorted(root.glob("*/.horus/engagement.yaml")):
    workspace = path.parent.parent
    try:
        eng = Store(workspace).read("engagement")
        if not isinstance(eng, dict) or not eng.get("code"):
            print(f"! {workspace.name}: the engagement record is empty or damaged")
            continue
        lang = engagement_language(eng)
        autonomy = (eng.get("settings") or {}).get("autonomy") or {}
        levels = {str(k): str(v) for k, v in (autonomy.get("levels") or {}).items()}
        free = [k for k in EMAIL_CLASSES if levels.get(k) in ("auto", "notify")]
        emails = "emails leave on their own" if len(free) == len(EMAIL_CLASSES) else ("the Supervisor approves every email" if not free else "some emails need the Supervisor")
        paused = " · PAUSED (horus resume)" if eng.get("status") == "paused" else ""
        print(f"- {workspace.name}: {NAMES.get(lang['primary'], lang['primary'])} · autonomy {autonomy.get('profile')} ({emails}){paused}")
    except Exception as exc:  # one unreadable engagement does not hide the others
        print(f"! {workspace.name}: could not be read ({type(exc).__name__})")
PY

say "Meetings: calendar (Google Meet, and Zoom if you use it):"
out="$(backend python -m horus_calendar check --offline)"; code=$?
printf '%s\n' "$out" | indent
[ "$code" -eq 0 ] && ok "meetings can be scheduled" || { warn "meetings cannot be scheduled yet: run ~/Horus/configure-calendar"; needs "calendar"; }

say "Meetings: the meeting service:"
out="$(backend horus-meet check-env)"; meet=$?
printf '%s\n' "$out" | indent
voice=0
if [ -f "$BACKEND/src/horus_voice/__main__.py" ]; then
  say "Meetings: the voice:"
  out="$(backend python -m horus_voice check --connect)"; voice=$?   # --connect also asks each vendor whether its key is accepted (exit 3: a key refused)
  printf '%s\n' "$out" | indent
fi
if [ "$meet" -eq 0 ] && [ "$voice" -eq 0 ]; then ok "Horus can take part in meetings"; else needs "meetings"; fi

say "Keys (checked with each vendor; values never shown):"
MS="$(getv MEETSTREAM_API_KEY)"; EL="$(getv ELEVENLABS_API_KEY)"; VID="$(getv ELEVENLABS_VOICE_ID)"
if [ -n "$MS" ]; then c="$(curl -s -o /dev/null --max-time 20 -w '%{http_code}' -H "Authorization: Token $MS" https://api.meetstream.ai/api/v1/bots)"; [ "$c" = "200" ] && ok "MeetStream key accepted (the fallback meeting service)" || warn "MeetStream key rejected (HTTP $c). It is only needed for the fallback meeting service; check it on app.meetstream.ai/api-keys"; else ok "MeetStream key not set (only needed for the fallback meeting service)"; fi
if [ -n "$EL" ]; then c="$(curl -s -o /dev/null --max-time 20 -w '%{http_code}' -H "xi-api-key: $EL" https://api.elevenlabs.io/v1/user)"; [ "$c" = "200" ] && ok "ElevenLabs key accepted" || warn "ElevenLabs key rejected (HTTP $c). Re-enter it with ~/Horus/configure-voice"
  if [ -n "$VID" ]; then vn="$(curl -s --max-time 20 -H "xi-api-key: $EL" "https://api.elevenlabs.io/v1/voices/$VID" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("name") or "")' 2>/dev/null)"; [ -n "$vn" ] && ok "fallback voice: $vn" || warn "the fallback voice ID is not in your ElevenLabs account: choose one under My Voices"; fi
else warn "ElevenLabs key not entered yet: run ~/Horus/configure-voice"; fi

say "ngrok:"; NG="$(command -v ngrok || echo "$HOME/.local/bin/ngrok")"
if [ -x "$NG" ]; then ok "installed"; ngrok_has_token && ok "authtoken saved" || warn "authtoken missing: run ~/Horus/install-ngrok and paste it"; d="$(getv NGROK_DOMAIN)"; [ -n "$d" ] && ok "static domain: $d" || warn "no static domain (optional; the address will change each time)"; else warn "ngrok not installed: run ~/Horus/install-ngrok"; fi
say "Tunnel:"; sh "$(dirname "$0")/tunnel.sh" status | indent

say "Website and intake:"
out="$(backend horus-intake check)"; code=$?
printf '%s\n' "$out" | indent
[ "$code" -eq 0 ] || needs "website intake"

say "Plugin:"
if CL="$(find_claude)"; then
  listed="$(env -u UV_PROJECT_ENVIRONMENT -u VIRTUAL_ENV "$CL" plugin list 2>/dev/null | grep -A3 "horus@")"
  [ -n "$listed" ] && printf '%s\n' "$listed" | indent || { warn "Horus plugin not installed yet: run ~/Horus/install-plugin"; needs "plugin"; }
else
  warn "the Claude app was not found on this Mac"; needs "plugin"
fi

if [ -z "$attention" ]; then
  say "Everything Horus needs is ready."
  exit 0
fi
say "Needs attention: $attention. Each part above says what to do."
exit 1
