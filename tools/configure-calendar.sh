#!/bin/sh
# Meetings: connect Horus to Google Calendar (Google Meet) and, optionally, Zoom.
# Asks for each thing in plain language. Files from Google are copied to ~/.horus (readable only by you), never into the
# project. Secrets are typed hidden and go only to backend/.env on this Mac. Press Enter to keep what is already set.
. "$(dirname "$0")/_common.sh"
[ -f "$ENV_FILE" ] || { cp "$BACKEND/.env.example" "$ENV_FILE"; chmod 600 "$ENV_FILE"; }
current() { grep "^$1=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2-; }
ask() { # ask KEY "question" [secret]
  key="$1"; q="$2"; secret="$3"; cur="$(current "$key")"
  if [ -n "$cur" ]; then hint=" (already set, press Enter to keep)"; else hint=""; fi
  printf '%s%s: ' "$q" "$hint"
  if [ "$secret" = "secret" ]; then stty -echo; read -r val; stty echo; printf '\n'; else read -r val; fi
  [ -n "$val" ] && set_env "$key" "$val"
  return 0
}
cal() { ( cd "$BACKEND" && ./uvw run --no-sync python -m horus_calendar "$@" ); }
clean_path() { # drag-and-drop adds quotes or backslashes before spaces: remove them
  printf '%s' "$1" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*$//" -e "s/^'\(.*\)'$/\1/" -e 's/^"\(.*\)"$/\1/' -e 's/\\\(.\)/\1/g'
}
[ -t 0 ] || die "this command asks you questions, so it must run in the Terminal panel. Click into the Terminal panel and type the command there."
[ -x "$BACKEND/uvw" ] || die "the backend is not set up yet. Run ~/Horus/setup first."
chmod 700 "$CONFIG_DIR" 2>/dev/null

say "Meetings configuration. Horus creates Google Meet and Zoom meetings itself and sends the invitations."
say "Step-by-step instructions for the Google and Zoom pages are in backend/src/horus_calendar/SETUP.md."

say "1. The Horus mailbox: the Google Workspace user that owns the calendar (for example the address Horus sends from)"
[ -n "$(current HORUS_GOOGLE_USER)" ] || [ -z "$(current HORUS_MAIL_USER)" ] || printf '   (Press Enter to use the mailbox already set for email.)\n'
ask HORUS_GOOGLE_USER "   Horus mailbox address"
[ -n "$(current HORUS_GOOGLE_USER)" ] || [ -n "$(current HORUS_MAIL_USER)" ] || die "no mailbox address yet. Run this again and type the Horus Google Workspace address."

say "2. Google sign-in (recommended). This needs the 'Desktop app' OAuth client file from Google Cloud (Part C of SETUP.md)."
found="$(ls -t "$HOME"/Downloads/client_secret_*.json 2>/dev/null | head -1)"
stored="$(current HORUS_GOOGLE_OAUTH_CLIENT_FILE)"; [ -n "$stored" ] || stored="$HOME/.horus/google-oauth-client.json"
if [ -f "$HOME/.horus/google-oauth.json" ]; then
  ok "a Google sign-in already exists."
  printf '   Press Enter to keep it, or type again and press Enter to sign in again (for example after "Sign-in expired"): '
elif [ -n "$found" ]; then
  printf '   Found %s in Downloads. Press Enter to use it, or drag another client file into this window and press Enter: ' "$(basename "$found")"
else
  printf '   Drag the downloaded client file (client_secret_....json) into this window and press Enter (or just Enter to skip): '
fi
read -r raw
path="$(clean_path "$raw")"
if [ "$path" = "again" ]; then
  path="$stored"; [ -f "$path" ] || path="$found"
  [ -n "$path" ] || warn "no client file is stored or in Downloads, so nothing changed. Download the client file from Google Cloud (Part C of SETUP.md) and run this again."
elif [ -z "$path" ] && [ ! -f "$HOME/.horus/google-oauth.json" ]; then
  path="$found"
fi
if [ -n "$path" ]; then
  cal install-file oauth-client "$path" || die "that file was not accepted. Read the message above, fix it and run ~/Horus/configure-calendar again."
  say "Your browser opens now. Sign in as the Horus mailbox, tick every box Google shows and press Continue. Nothing needs to be copied or pasted."
  cal login || die "the sign-in did not finish. Read the message above and run ~/Horus/configure-calendar again."
elif [ ! -f "$HOME/.horus/google-oauth.json" ]; then
  say "   No sign-in was set up. If your Google organisation allows service-account keys you can use one instead (SETUP.md, Part G)."
  printf '   Path of the service-account key file (.json), or Enter to skip: '
  read -r raw
  path="$(clean_path "$raw")"
  if [ -n "$path" ]; then
    cal install-file service-account "$path" || die "that file was not accepted. Read the message above and run ~/Horus/configure-calendar again."
  fi
fi

say "3. Zoom (optional; press Enter on each to skip). From your Zoom 'Server-to-Server OAuth' app (Part H of SETUP.md)."
ask ZOOM_ACCOUNT_ID "   Zoom Account ID"
ask ZOOM_CLIENT_ID "   Zoom Client ID"
ask ZOOM_CLIENT_SECRET "   Zoom Client Secret" secret
ask ZOOM_USER "   Zoom host email (the licensed Zoom user who owns the meetings)"

say "Saved. Checking what works now (this only reads; no meeting is created and nobody is emailed):"
cal check
code=$?
if [ "$code" -ne 0 ]; then say "Something is still missing. Read the lines marked above; each says what to do. You can run ~/Horus/configure-calendar again at any time."; fi
exit 0
