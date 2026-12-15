# Horus website

The site at https://horushq.ai: Arabic at `/` (the default), English at `/en/`. The guide to writing a scope of work was taken off the site on 15 December 2026, and its old addresses (`/scope-of-work/`, `/en/scope-of-work/`) lead to the scope section of the home page. The pages are static, built by a standard-library Python script (no Node). One Cloudflare Worker, `horus-site`, serves them together with the request API that the intake watcher on the Mac polls.

## What is where

- `content/`: all the text. `ar.py` and `en.py` hold the home page, `guide_ar.py` and `guide_en.py` the text of the downloadable templates (the guide pages are no longer built), and `shared.py` what both languages use. Arabic and English must have the same keys, and the build checks this.
- `lib/pages.py`: the page templates. `src/styles.css` and `src/site.js` are the only stylesheet and script. The build adds the brand fonts, tokens and marks from `brand/`.
- `assets/`: committed files that the build copies and fingerprints. `media/` holds the two demo clips and their posters, `samples/` the sample pages (the "what you receive" exhibits and the pages shown in demo steps 02 and 04) with `manifest.json`, `downloads/` the scope-of-work templates (DOCX and PDF, in Arabic and English), and `og/` the sharing images.
- `worker/worker-src.js`: the Worker. `worker/build.py` stamps the version into `dist/worker.js`, and `worker/deploy.py` publishes.
- `tools/`:
  - `devserver.py` runs a local preview with a stand-in request API.
  - `make-media.py` cuts the demo clips. It needs `--ffmpeg` and `--source`, the recording, which is not in the repository; its header lists every cut and the reason for it.
  - `make-samples.py` turns the engine's page renders (PNG) into the sample WebPs named in `assets/samples/manifest.json`.
  - `make-templates.py` writes the templates; it needs Chrome.
  - `render.py og` draws the sharing images; it also needs Chrome.

## Build and preview (from the repository root)

```
python3 web/build.py
python3 web/tools/devserver.py
```

The build writes `web/dist`: the pages, `/assets/` (fingerprinted and cached for a year), `/media/` (the clips), `404.html`, `robots.txt`, `sitemap.xml`, `_headers` and `worker.js`. `python3 web/build.py --check` checks only that the two languages match. The preview runs at http://localhost:8790. It answers the forms the way the Worker does and keeps test requests in `~/.horus-site-dev-requests`.

The pages make no third-party requests, set no cookies and load nothing they do not ship. The Worker sends a strict Content Security Policy, so the pages carry no inline script or style.

## Publish

`~/Horus/deploy-site` runs the build and then `web/worker/deploy.py`; `~/Horus/deploy-site --dry-run` needs no token. Run directly, the script works in four ways:

```
python3 web/worker/deploy.py --dry-run
python3 web/worker/deploy.py
python3 web/worker/deploy.py status
python3 web/worker/deploy.py rollback
```

- `--dry-run` builds, then prints every file it would upload with its size and type, the Worker script, the bindings (names only), the Email Routing and DNS position and the steps. It calls nothing, needs no token and writes nothing to `backend/.env`.
- With no argument it publishes:
  - It uploads `web/dist` as Workers Static Assets through Cloudflare's REST API, without wrangler. Only new or changed files are sent, and each file can be at most 25 MiB.
  - It uploads the Worker with these bindings: `ASSETS`, the KV namespace `horus-intake` as `INTAKE`, `INTAKE_TOKEN`, `SITE_DOMAIN`, `NOTIFY_TO`, and `NOTIFY` when allowed (see below).
  - It turns on the workers.dev test address and enforces HTTPS on the zone.
  - It waits up to 90 seconds for the live site to report the new build, then checks it: both home pages, the security headers, the `/en` redirect, the old guide address leading to the scope section, the 404 page, the asset cache, the byte ranges on the clips and the `/api/health` version.
  - If a home page or the request API fails (checked twice, 15 seconds apart), or an address that answered before stops answering, it deploys the Worker version that served before the run again and stops with an error. Each version keeps its own files, so the site comes back exactly as it was. The other checks are reported but do not trigger this.
- `status` reports only and changes nothing. It names the version serving now and the one a rollback would restore.
- `rollback` serves the previous version again (`rollback VERSION_ID` picks one). It uploads nothing.

Going back, by itself or by `rollback`, changes only which Worker version serves the site. The stored requests in KV, Email Routing, DNS and the domains are not part of a version and stay as they are. The deploy reuses the Worker `horus-site`, the KV namespace and the custom domains already attached to it, and changes no DNS record unless `HORUS_SITE_DNS=on`.

Cloudflare serves `/assets/*` directly. Every other path runs the Worker first: it answers `/api/*`, serves the clips under `/media/` with byte ranges (Safari needs them), and adds the security headers to the pages.

Settings in `backend/.env`:

- `CLOUDFLARE_API_TOKEN`
- `CLOUDFLARE_ACCOUNT_ID` (written on the first run)
- `HORUS_SITE_DOMAIN` (default horushq.ai)
- `HORUS_INTAKE_TOKEN` (generated if missing)
- `HORUS_INTAKE_NOTIFY_EMAIL`, or `HORUS_MAIL_USER`
- `HORUS_SITE_URL` (written by the deploy)
- `HORUS_SITE_EMAIL_ROUTING`
- `HORUS_SITE_DNS`

## Email Routing and DNS

The deploy never enables, disables or edits Cloudflare Email Routing or any DNS record unless `backend/.env` explicitly asks for it. If a switch is not set, everything is left as it is.

- `HORUS_SITE_EMAIL_ROUTING=on` lets it enable Email Routing, add the notification address and forward intake@ and hello@ to it.
- `HORUS_SITE_DNS=on` lets it add the zone and attach horushq.ai and www to the Worker. Attaching creates DNS records and can replace a conflicting A, AAAA or CNAME record.

Even with `HORUS_SITE_EMAIL_ROUTING=on`, the deploy first reads the zone's MX records. It touches nothing, and says why in plain words, unless every record is Cloudflare's (`*.mx.cloudflare.net`). When the domain's mail is on Google Workspace, it leaves Email Routing alone, so the mailbox cannot be taken over.

The Worker's own notification email, the `NOTIFY` send_email binding, is attached only when a read-only check finds Email Routing already enabled and the notification address verified. Without it, the site keeps working and requests are stored as before. The intake watcher on the Mac picks them up by polling `/api/intake/pending`, so nothing is missed.

## Request API

These are unchanged, and `backend/src/horus_intake` depends on them:

- `POST /api/requests`: multipart with `scope_file`, or urlencoded.
- `GET /api/health`.
- With the bearer `HORUS_INTAKE_TOKEN`:
  - `GET /api/intake/pending`
  - `GET /api/intake/requests/{id}`
  - `GET /api/intake/requests/{id}/file`
  - `POST /api/intake/requests/{id}/ack`

The forms send one new field, `language`, which is `ar` or `en`. It is the language the whole engagement runs in. The Worker validates it, stores it on the record, returns it through the intake API and shows it in the notification. A request without it counts as Arabic.

## Swapping the sample pages

The sample pages come from the engine's renders of a fictional engagement on e-invoicing for smaller firms. `assets/samples/manifest.json` says which page shows where:

- `pages.ar` and `pages.en` list, in order, the exhibits under "what you receive" on each page.
- `items` gives each exhibit its source PNG per language, title, caption and alt text. A portrait page is marked `tall` and spans two rows.
- `stills` holds the note page of demo step 02 and the deck cover of step 04.
- `recommendation` and `display_note` hold the text under the exhibits.

To swap a page, change its `source` or add an item and list its id under `pages`. Then run `python3 web/tools/make-samples.py --ffmpeg /path/to/ffmpeg --from /path/to/samples` (the folder with `deck-ar`, `deck-en`, `doc-ar`, `note-ar` and `note-en`), check the texts in the manifest and rebuild. Slide numbers move when the engine adds a slide, so check every source by eye after a re-render. Value to society and the budget effect stay separate figures: recovered VAT is a transfer and is never counted inside value to society.
