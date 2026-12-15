#!/bin/sh
# Publish the website and its intake API to Cloudflare (free plan), check the live site and go back to the previous
# version if it is broken, then report what is still needed from you. Safe to run as often as you like.
# Email Routing and DNS stay as they are unless backend/.env sets HORUS_SITE_EMAIL_ROUTING=on or HORUS_SITE_DNS=on.
# Usage: ~/Horus/deploy-site     ~/Horus/deploy-site --dry-run     ~/Horus/deploy-site status     ~/Horus/deploy-site rollback
. "$(dirname "$0")/_common.sh"
case " $* " in
  *" --dry-run "*) exec python3 "$REPO/web/worker/deploy.py" "$@" ;;  # builds and prints the plan; no token, no network
esac
grep -q '^CLOUDFLARE_API_TOKEN=.\{1,\}' "$ENV_FILE" 2>/dev/null || die "no Cloudflare token yet: run ~/Horus/configure-site first"
case "$1" in
  status|rollback) ;;
  *) sh "$REPO/web/build-standalone.sh" >/dev/null || die "could not build the site (web/build-standalone.sh)" ;;
esac
exec python3 "$REPO/web/worker/deploy.py" "$@"
