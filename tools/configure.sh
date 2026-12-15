#!/bin/sh
# Step 2: the Horus mailbox. Horus reads and sends email from its own mailbox on the company domain (a Google Workspace
# user on horushq.ai), never from anyone's personal account. This asks for each value in plain language; the app
# password is typed hidden and nothing is shown back. Everything is stored only in backend/.env on this Mac (readable
# only by you). Press Enter to keep a value that is already set. You can run this again at any time.
# Meetings are set up separately: ~/Horus/configure-calendar (Google Meet, Zoom) and ~/Horus/configure-voice (the voice).
. "$(dirname "$0")/_common.sh"
[ -t 0 ] || die "this command asks you questions, so it must run in the Terminal panel. Click into the Terminal panel and type the command there."
[ -x "$BACKEND/uvw" ] || die "the backend is not set up yet. Run ~/Horus/setup first."
[ -f "$ENV_FILE" ] || { cp "$BACKEND/.env.example" "$ENV_FILE"; chmod 600 "$ENV_FILE"; }
trap 'stty echo 2>/dev/null' EXIT
trap 'stty echo 2>/dev/null; printf "\n"; exit 130' INT TERM

current() { grep "^$1=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2-; }
py() { ( cd "$BACKEND" && ./uvw run --no-sync python -c "$@" ) 2>/dev/null; }
is_personal() { py 'import sys; from horus_mail.client import is_personal_address; sys.exit(0 if is_personal_address(sys.argv[1]) else 1)' "$1"; }
masked() { py 'import sys; from horus_mail.client import mask_address; print(mask_address(sys.argv[1]))' "$1"; }
is_address() { printf '%s' "$1" | grep -Eq '^[^@[:space:]<>]+@[^@[:space:]<>]+\.[A-Za-z]{2,}$'; }
read_line() { # read_line "question" [secret]: the answer, with spaces around it removed, in $answer
  printf '%s: ' "$1"
  if [ "$2" = "secret" ]; then stty -echo; read -r answer; stty echo; printf '\n'; else read -r answer; fi
  answer="$(printf '%s' "$answer" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
}
ask_address() { # ask_address KEY "question" company|any [default]
  key="$1"; question="$2"; kind="$3"; default="$4"; cur="$(current "$key")"
  if [ -n "$cur" ]; then hint=" (now $( [ "$kind" = company ] && is_personal "$cur" && masked "$cur" || printf '%s' "$cur" ); press Enter to keep it)"
  elif [ -n "$default" ]; then hint=" (press Enter for $default)"; else hint=""; fi
  while :; do
    read_line "$question$hint"
    if [ -z "$answer" ]; then
      [ -z "$cur" ] && [ -n "$default" ] && set_env "$key" "$default"
      return 0
    fi
    if ! is_address "$answer"; then warn "that is not an email address. Type the whole address, with the part after the @."; continue; fi
    if [ "$kind" = company ] && is_personal "$answer"; then
      warn "that is a personal address. Horus writes only from its own mailbox on horushq.ai: create it first (see above), then type its address here."
      continue
    fi
    set_env "$key" "$answer"
    return 0
  done
}

say "The Horus mailbox. You will be asked five things."
say "Horus has its own mailbox: a Google Workspace user on horushq.ai (normally horus@horushq.ai) that people see as
hello@horushq.ai. Google's mail servers are the same as Gmail's, so there is no server to type in. It is never your
personal Gmail. If the user does not exist yet, a Workspace administrator creates it first in the Google Admin console
(admin.google.com, Directory, Users, Add new user)."

say "1. The Horus mailbox: the full address of the Google Workspace user Horus signs in as."
ask_address HORUS_MAIL_USER "   Horus mailbox address" company
cur_user="$(current HORUS_MAIL_USER)"
[ -n "$cur_user" ] && is_personal "$cur_user" && warn "the mailbox is still a personal address ($(masked "$cur_user")). Horus sends nothing on its own from it; run this again once the Horus mailbox exists."

say "2. An app password for that mailbox.
   An app password is a 16-letter code that Google makes for one program. Horus signs in with it instead of the
   mailbox's real password, which Horus never needs: never type the real password here. You can cancel the code at any
   time on the same Google page; the real password is not affected.
   To make one: open a private browser window and sign in to Google as the Horus mailbox (not as yourself). Open
   myaccount.google.com, Security, and turn on 2-Step Verification. Then open myaccount.google.com/apppasswords, type
   Horus as the name and click Create. Copy the 16 letters Google shows (the spaces do not matter).
   If that page says the setting is not available, 2-Step Verification is not on yet for this user, or the Workspace
   administrator does not allow it (Google Admin console, Security, Authentication, 2-Step Verification)."
if [ -n "$(current HORUS_MAIL_APP_PASSWORD)" ]; then hint=" (already set, press Enter to keep it)"; else hint=""; fi
while :; do
  read_line "   App password$hint" secret
  code="$(printf '%s' "$answer" | tr -d '[:space:]')"
  [ -z "$code" ] && break
  if printf '%s' "$code" | grep -Eq '^[A-Za-z]{16}$'; then set_env HORUS_MAIL_APP_PASSWORD "$code"; ok "app password saved"; break; fi
  warn "that is not an app password: Google's app passwords are 16 letters. Type it again (or press Enter to skip)."
done

say "3. The address people see and reply to.
   Normally hello@horushq.ai. For Gmail to send from it, it must belong to the Horus user: in the Google Admin console
   open Directory, Users, the Horus user, User information, Alternate email addresses, and add it. Then, signed in as
   the Horus mailbox, open Gmail, Settings, See all settings, Accounts, 'Send mail as', add the address and keep
   'Treat as an alias' ticked. Until then Gmail sends from the mailbox's own address instead."
ask_address HORUS_MAIL_FROM_ADDRESS "   Public address" company "hello@horushq.ai"

say "4. The sender name people see next to that address."
cur_name="$(current HORUS_MAIL_FROM_NAME)"
read_line "   Sender name ($( [ -n "$cur_name" ] && printf 'now %s; press Enter to keep it' "$cur_name" || printf 'press Enter for Horus' ))"
if [ -n "$answer" ]; then set_env HORUS_MAIL_FROM_NAME "$answer"; elif [ -z "$cur_name" ]; then set_env HORUS_MAIL_FROM_NAME "Horus"; fi

say "5. Your own address, for copies.
   Horus sends email to clients on its own. Every email it sends also goes to you as a blind copy (the recipients do not
   see it), so you always know what left in Horus's name. Use any address you read, a personal one included."
ask_address HORUS_OPERATOR_EMAIL "   Your address for blind copies" any

say "Saved to backend/.env. Checking the mailbox now (this signs in and reads nothing; no email is sent):"
report="$( cd "$BACKEND" && ./uvw run --no-sync horus-mail check --connect 2>&1 )"; result=$?
printf '%s\n' "$report" | sed 's/^/  /'
case "$result" in
  0) ok "the Horus mailbox is ready" ;;
  2) warn "something is still missing (the line above says what). Run ~/Horus/configure again to enter it." ;;
  4) warn "Horus is set to write from a personal address. Create the Horus mailbox, then run ~/Horus/configure again and type its address." ;;
  *) warn "read the lines above. If Google refused the sign-in, the app password was probably mistyped: make a new one and run ~/Horus/configure again. If it says IMAP is off, a Workspace administrator turns on 'POP and IMAP access' (Google Admin console, Apps, Google Workspace, Gmail, End User Access)." ;;
esac
say "Next: ~/Horus/configure-calendar (meetings), $( [ -f "$(dirname "$0")/configure-voice.sh" ] && printf '~/Horus/configure-voice (the meeting voice), ' )then ~/Horus/check to see what is ready."
