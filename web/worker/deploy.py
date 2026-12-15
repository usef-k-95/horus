#!/usr/bin/env python3
"""Publish the Horus website and its intake API to Cloudflare (free plan) through the REST API: no Node, no Wrangler.

    python3 web/worker/deploy.py              build, publish, check the live site, go back if it is broken
    python3 web/worker/deploy.py --dry-run    build and print what would be uploaded; calls nothing, needs no token
    python3 web/worker/deploy.py status       read-only report, with the version serving now
    python3 web/worker/deploy.py rollback     serve the previous version again (or: rollback VERSION_ID)

The site is Workers Static Assets: every file in web/dist (pages, assets, clips, templates) is uploaded through an
asset-upload session and bound to the Worker as ASSETS; the Worker (web/dist/worker.js) runs first for every path
except /assets/*, answers /api/*, serves /media/* with byte ranges and adds the security headers to the pages.

Reads backend/.env. Names only: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (optional, written back when found),
HORUS_SITE_DOMAIN (default horushq.ai), HORUS_INTAKE_NOTIFY_EMAIL or HORUS_MAIL_USER (optional: where the Worker's
notification email goes), HORUS_INTAKE_TOKEN (generated and written back if missing), HORUS_SITE_URL (written back),
and two switches that are off unless set to "on":
  HORUS_SITE_EMAIL_ROUTING   lets the deploy enable Cloudflare Email Routing, add the notification address and forward
                             intake@ and hello@, and only after it has read the zone's MX records and found them all to
                             be Cloudflare's. Absent, Email Routing is never enabled, disabled or edited.
  HORUS_SITE_DNS             lets the deploy add the zone if it is missing and attach the domain to the Worker, deleting
                             a conflicting A, AAAA or CNAME record for the domain or www. Absent, no DNS record is
                             created, changed or deleted: a domain that is already attached stays attached.
The NOTIFY email binding is attached only when a read-only check finds Email Routing already enabled and the
notification address verified. Without it the Worker stores every request as before and sends no email; the intake
watcher on the Mac polls /api/intake/pending, so nothing is lost.
Every upload is a new Worker version, and each version keeps its own set of files. Before uploading, the deploy
notes the version serving now; after it, it waits for the live site to report the new build and checks it. If a home
page or the intake API fails (checked twice), or an address that answered before the deploy
stops answering, it deploys the noted version again, so the site and its files are back as they were, and stops with
an error. KV (the stored requests), Email Routing, DNS and the domains are not part of a version and are not touched
by going back.
Normally run through tools/deploy-site.sh. Works with the system python3 (3.9)."""
import base64
import gzip
import hashlib
import http.client
import importlib.util
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
DIST = WEB / "dist"
REPO = WEB.parent
ENV_FILE = REPO / "backend" / ".env"
API = "https://api.cloudflare.com/client/v4"
SCRIPT = "horus-site"
KV_TITLE = "horus-intake"
COMPAT_DATE = "2026-01-01"
WAIT_SECONDS = 90  # how long a new or restored version may take to show on the live site
POLL_SECONDS = 3
RECHECK_SECONDS = 15  # a failed critical check is run again after this pause before the deploy goes back
NOT_ASSETS = {"worker.js", "_headers", "_redirects"}  # the script and the two configuration files are not served
MAX_ASSET = 25 * 1024 * 1024  # Workers Static Assets: largest single file
BUCKET_BYTES = 40 * 1024 * 1024  # keep one upload request well under the request size limit
ASSET_CONFIG = {
    "html_handling": "auto-trailing-slash",  # /en serves /en/index.html under /en/; /index.html redirects to /
    "not_found_handling": "404-page",  # unknown paths get /404.html with status 404
    "run_worker_first": ["/*", "!/assets/*"],  # the Worker sees pages, /api/* and /media/*; /assets/* is served directly
}
TYPES = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8",
         "svg": "image/svg+xml", "webp": "image/webp", "png": "image/png", "jpg": "image/jpeg", "woff2": "font/woff2",
         "mp4": "video/mp4", "vtt": "text/vtt; charset=utf-8", "txt": "text/plain; charset=utf-8",
         "xml": "application/xml; charset=utf-8", "json": "application/json", "pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
EMAIL_ROUTING_NOTE = ("Email Routing and DNS are left exactly as they are unless backend/.env sets HORUS_SITE_EMAIL_ROUTING=on "
                      "(and, for DNS, HORUS_SITE_DNS=on). Even then, Email Routing is touched only if every MX record of the "
                      "domain is Cloudflare's, so a mailbox on Google Workspace cannot be taken over. The Worker's own "
                      "notification email (the NOTIFY binding) is attached only when Email Routing is already enabled and the "
                      "notification address verified; without it the site keeps working, requests are stored as before, and "
                      "the intake watcher on the Mac picks them up by polling /api/intake/pending.")


def say(msg):
    print("\n" + msg)


def ok(msg):
    print("  + " + msg)


def warn(msg):
    print("  ! " + msg)


def fail(msg):
    print("\n  x " + msg + "\n", file=sys.stderr)
    sys.exit(1)


def switch(env, name):
    return (env.get(name) or "").strip().lower() == "on"


def read_env():
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    for k, v in os.environ.items():
        if k.startswith(("CLOUDFLARE_", "HORUS_")) and v:
            values[k] = v
    return values


def set_env(key, value):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key:
            out.append("%s=%s" % (key, value))
            done = True
        else:
            out.append(line)
    if not done:
        out.append("%s=%s" % (key, value))
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    os.chmod(ENV_FILE, 0o600)


class CloudflareError(Exception):
    def __init__(self, status, errors, path):
        self.status, self.errors, self.path = status, errors, path
        detail = "; ".join("%s %s" % (e.get("code"), e.get("message")) for e in errors) if errors else ""
        super().__init__("HTTP %s on %s%s" % (status, path, (": " + detail) if detail else ""))


def first(err):
    return err.errors[0].get("message", str(err)) if getattr(err, "errors", None) else str(err)


class CF:
    def __init__(self, token):
        self.token = token

    def call(self, method, path, body=None, params=None, multipart=None, bearer=None):
        url = API + path + (("?" + urllib.parse.urlencode(params)) if params else "")
        headers = {"Authorization": "Bearer " + (bearer or self.token), "Accept": "application/json"}
        data = None
        if multipart is not None:
            boundary = "----horus" + uuid.uuid4().hex
            chunks = []
            for name, filename, ctype, content in multipart:
                disp = 'form-data; name="%s"' % name + ('; filename="%s"' % filename if filename else "")
                chunks.append(("--%s\r\nContent-Disposition: %s\r\nContent-Type: %s\r\n\r\n" % (boundary, disp, ctype)).encode() + content + b"\r\n")
            chunks.append(("--%s--\r\n" % boundary).encode())
            data = b"".join(chunks)
            headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload, status = resp.read(), resp.status
        except urllib.error.HTTPError as e:
            payload, status = e.read(), e.code
        except urllib.error.URLError as e:
            raise CloudflareError(0, [{"code": 0, "message": "network error: %s" % e.reason}], path)
        try:
            parsed = json.loads(payload or b"{}")
        except ValueError:
            parsed = {"success": False, "errors": [{"code": status, "message": payload[:300].decode(errors="replace")}]}
        if not parsed.get("success", False):
            raise CloudflareError(status, parsed.get("errors") or [], path)
        return parsed.get("result")

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body=body, **kw)

    def put(self, path, body=None, **kw):
        return self.call("PUT", path, body=body, **kw)

    def patch(self, path, body=None, **kw):
        return self.call("PATCH", path, body=body, **kw)

    def delete(self, path, **kw):
        return self.call("DELETE", path, **kw)



# ---- the files -----------------------------------------------------------------------------------
def build_site():
    """The full build (pages, assets, worker.js) through web/build.py; returns the Worker script."""
    spec = importlib.util.spec_from_file_location("horus_site_build", WEB / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.build()
    return (DIST / "worker.js").read_bytes()


def local_version():
    m = re.search(r'const VERSION = "([0-9a-f]+)";', (DIST / "worker.js").read_text(encoding="utf-8"))
    return m.group(1) if m else None


def content_type(path):
    return TYPES.get(path.suffix.lstrip(".").lower(), "application/octet-stream")


def asset_hash(data, path):
    """The key Cloudflare stores a file under: 32 hex characters of a SHA-256 over the base64 content and the file
    extension, the scheme of Cloudflare's direct-upload guide. Identical files keep their key, so only changes upload."""
    return hashlib.sha256(base64.b64encode(data) + path.suffix.lstrip(".").encode()).hexdigest()[:32]


def collect():
    """Every file of web/dist the site serves, with hash, size and type; and what stays out."""
    files, skipped = {}, []
    for p in sorted(DIST.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(DIST).as_posix()
        if rel in NOT_ASSETS or any(part.startswith(".") for part in rel.split("/")):
            skipped.append(rel)
            continue
        data = p.read_bytes()
        if len(data) > MAX_ASSET:
            fail("%s is %.1f MB: Workers Static Assets take files up to 25 MiB" % (rel, len(data) / 1048576))
        files["/" + rel] = {"path": p, "size": len(data), "hash": asset_hash(data, p), "type": content_type(p)}
    return files, skipped


def asset_config():
    cfg = dict(ASSET_CONFIG)
    for name in ("_headers", "_redirects"):
        p = DIST / name
        if p.exists():
            cfg[name] = p.read_text(encoding="utf-8")
    return cfg


def human(n):
    return "%d B" % n if n < 1024 else "%.1f KB" % (n / 1024) if n < 1048576 else "%.1f MB" % (n / 1048576)


# ---- Cloudflare steps ------------------------------------------------------------------------------
def step_token(cf):
    try:
        r = cf.get("/user/tokens/verify")
    except CloudflareError as e:
        fail("Cloudflare rejected the token (%s). Run ~/Horus/configure-site and paste it again." % first(e))
    if (r or {}).get("status") != "active":
        fail("the Cloudflare token is not active (status %s)" % (r or {}).get("status"))
    ok("Cloudflare token accepted")


def step_account(cf, env, write=True):
    acc = env.get("CLOUDFLARE_ACCOUNT_ID")
    if acc:
        return acc
    try:
        accounts = cf.get("/accounts", params={"per_page": 50}) or []
    except CloudflareError as e:
        fail("could not list your Cloudflare accounts with this token (%s). Either give the token 'Account Settings: Read', or run ~/Horus/configure-site and enter the Account ID (Cloudflare dashboard, Workers & Pages, Overview, right-hand column)." % first(e))
    if len(accounts) == 1:
        if write:
            set_env("CLOUDFLARE_ACCOUNT_ID", accounts[0]["id"])
        ok("account: %s" % accounts[0].get("name"))
        return accounts[0]["id"]
    if not accounts:
        fail("the token sees no Cloudflare account; check 'Account Resources' when creating it")
    fail("the token sees several accounts: " + ", ".join("%s (%s)" % (a.get("name"), a["id"]) for a in accounts) + ". Run ~/Horus/configure-site and enter the one to use.")


def step_zone(cf, account, domain, may_add):
    zones = cf.get("/zones", params={"name": domain}) or []
    if zones:
        return zones[0]
    if not may_add:
        fail("%s is not on this Cloudflare account. Add it in the dashboard (Add a domain, Free plan), or set HORUS_SITE_DNS=on in backend/.env to let the deploy add it; then run this again." % domain)
    try:
        z = cf.post("/zones", {"name": domain, "account": {"id": account}, "type": "full"})
        ok("added %s to Cloudflare" % domain)
        return z
    except CloudflareError as e:
        fail("could not add %s to Cloudflare (%s). Add it in the dashboard instead: Add a domain, %s, Free plan; then run this again." % (domain, first(e), domain))


def step_zone_settings(cf, zone):
    for name, value in (("always_use_https", "on"), ("min_tls_version", "1.2")):
        try:
            cf.patch("/zones/%s/settings/%s" % (zone["id"], name), {"value": value})
        except CloudflareError as e:
            warn("zone setting %s: %s" % (name, first(e)))
    ok("HTTPS enforced")


def step_kv(cf, account):
    spaces = cf.get("/accounts/%s/storage/kv/namespaces" % account, params={"per_page": 100}) or []
    for s in spaces:
        if s.get("title") == KV_TITLE:
            return s["id"]
    s = cf.post("/accounts/%s/storage/kv/namespaces" % account, {"title": KV_TITLE})
    ok("request store created")
    return s["id"]


# ---- Email Routing: read-only unless HORUS_SITE_EMAIL_ROUTING=on, and never over someone else's MX records ----
def mx_records(cf, zone):
    """The zone's MX targets, or (None, reason) when they cannot be read."""
    try:
        recs = cf.get("/zones/%s/dns_records" % zone["id"], params={"type": "MX", "per_page": 100}) or []
    except CloudflareError as e:
        return None, first(e)
    return sorted((r.get("content") or "").lower().rstrip(".") for r in recs), None


def cloudflare_mx(targets):
    return bool(targets) and all(t.endswith(".mx.cloudflare.net") for t in targets)


def mail_owner(st):
    if st["mx"] is None:
        return "unknown (the MX records could not be read: %s)" % st["mx_error"]
    if not st["mx"]:
        return "nobody (the domain has no MX records)"
    if cloudflare_mx(st["mx"]):
        return "Cloudflare Email Routing"
    if all("google" in t for t in st["mx"]):
        return "Google (%s)" % ", ".join(st["mx"])
    return ", ".join(st["mx"])


def email_status(cf, account, zone, notify_to):
    """Read-only: who receives the domain's mail, whether Email Routing is on, whether the address is verified."""
    st = {"routing": False, "verified": False, "rules": [], "mx": None, "mx_error": None}
    st["mx"], st["mx_error"] = mx_records(cf, zone)
    try:
        st["routing"] = bool((cf.get("/zones/%s/email/routing" % zone["id"]) or {}).get("enabled"))
    except CloudflareError:
        pass
    if notify_to:
        try:
            addrs = cf.get("/accounts/%s/email/routing/addresses" % account, params={"per_page": 50}) or []
            match = next((a for a in addrs if (a.get("email") or "").lower() == notify_to.lower()), None)
            st["verified"] = bool(match and match.get("verified"))
        except CloudflareError:
            pass
    if st["routing"]:
        try:
            rules = cf.get("/zones/%s/email/routing/rules" % zone["id"], params={"per_page": 50}) or []
            st["rules"] = sorted(m["value"] for r in rules for m in r.get("matchers", []) if m.get("type") == "literal")
        except CloudflareError:
            pass
    return st


def mx_refusal(domain, st):
    if st["mx"] is None:
        return ("the deploy could not read the MX records of %s (%s), so it did not touch Email Routing. Give the token "
                "'Zone: DNS: Read' to let it check." % (domain, st["mx_error"]))
    if not st["mx"]:
        return ("%s has no MX records. Turning on Email Routing would add Cloudflare's and decide where the domain's mail "
                "goes, so the deploy left it alone. Set it up in the Cloudflare dashboard if that is what you want." % domain)
    return ("the MX records of %s point to %s, not to Cloudflare: the domain's mail is delivered elsewhere (Google Workspace, "
            "for example). Turning on Cloudflare Email Routing would replace those records and the mailbox would stop "
            "receiving mail, so the deploy did not touch it. Nothing is lost: the intake watcher polls the request API."
            % (domain, ", ".join(st["mx"])))


def step_email_routing(cf, account, zone, domain, notify_to):
    """Runs only with HORUS_SITE_EMAIL_ROUTING=on, and changes something only when every MX record is Cloudflare's."""
    st = email_status(cf, account, zone, notify_to)
    if not cloudflare_mx(st["mx"]):
        warn("Email Routing: " + mx_refusal(domain, st))
        return st
    if not st["routing"]:
        try:
            cf.post("/zones/%s/email/routing/enable" % zone["id"])
            st["routing"] = True
            ok("Email Routing enabled on %s" % domain)
        except CloudflareError as e:
            warn("Email Routing not enabled: %s" % first(e))
    if not notify_to:
        warn("no notification address (HORUS_INTAKE_NOTIFY_EMAIL) is set, so no address or forwarding rule was added")
        return st
    try:
        addrs = cf.get("/accounts/%s/email/routing/addresses" % account, params={"per_page": 50}) or []
        match = next((a for a in addrs if (a.get("email") or "").lower() == notify_to.lower()), None)
        if not match:
            match = cf.post("/accounts/%s/email/routing/addresses" % account, {"email": notify_to}) or {}
            ok("Cloudflare sent a verification email to the notification address")
        st["verified"] = bool(match.get("verified"))
    except CloudflareError as e:
        warn("notification address: %s" % first(e))
    if st["routing"]:
        try:
            rules = cf.get("/zones/%s/email/routing/rules" % zone["id"], params={"per_page": 50}) or []
            existing = {m["value"] for r in rules for m in r.get("matchers", []) if m.get("type") == "literal"}
            for local in ("intake", "hello"):
                addr = "%s@%s" % (local, domain)
                if addr in existing:
                    continue
                cf.post("/zones/%s/email/routing/rules" % zone["id"], {"name": local, "enabled": True, "matchers": [{"type": "literal", "field": "to", "value": addr}], "actions": [{"type": "forward", "value": [notify_to]}]})
                ok("%s forwards to the notification address" % addr)
                existing.add(addr)
            st["rules"] = sorted(existing)
        except CloudflareError as e:
            warn("forwarding rules: %s (retried on the next run)" % first(e))
    return st


# ---- the site ------------------------------------------------------------------------------------------
def upload_assets(cf, account, files):
    """Asset-upload session, then the files Cloudflare does not have yet, in the batches it asks for."""
    manifest = {k: {"hash": v["hash"], "size": v["size"]} for k, v in files.items()}
    session = cf.post("/accounts/%s/workers/scripts/%s/assets-upload-session" % (account, SCRIPT), {"manifest": manifest}) or {}
    jwt, buckets = session.get("jwt"), session.get("buckets") or []
    if not jwt:
        fail("Cloudflare opened no asset-upload session (its answer carried no upload token)")
    by_hash = {v["hash"]: v for v in files.values()}
    ok("%d of %d files are new or changed" % (sum(len(b) for b in buckets), len(files)))
    completion = None if buckets else jwt  # nothing to upload: the session token is already the completion token
    for i, bucket in enumerate(buckets, 1):
        parts = []
        for h in bucket:
            f = by_hash.get(h)
            if not f:
                fail("Cloudflare asked for a file this build does not have (%s)" % h)
            parts.append((h, h, f["type"], base64.b64encode(f["path"].read_bytes())))
        res = cf.post("/accounts/%s/workers/assets/upload" % account, params={"base64": "true"}, multipart=parts, bearer=jwt) or {}
        if res.get("jwt"):
            completion = res["jwt"]
        ok("uploaded batch %d of %d (%d files)" % (i, len(buckets), len(bucket)))
    if not completion:
        fail("the asset upload ended without a completion token from Cloudflare; run the deploy again")
    return completion


def step_upload(cf, account, code, bindings, completion):
    metadata = {"main_module": "worker.js", "compatibility_date": COMPAT_DATE, "bindings": bindings,
                "assets": {"jwt": completion, "config": asset_config()}, "observability": {"enabled": True}}
    parts = [("metadata", None, "application/json", json.dumps(metadata).encode()),
             ("worker.js", "worker.js", "application/javascript+module", code)]
    return cf.put("/accounts/%s/workers/scripts/%s" % (account, SCRIPT), multipart=parts)


def step_workers_dev(cf, account, create=True):
    sub = None
    try:
        sub = (cf.get("/accounts/%s/workers/subdomain" % account) or {}).get("subdomain")
    except CloudflareError:
        sub = None
    if not sub and create:
        try:
            sub = (cf.put("/accounts/%s/workers/subdomain" % account, {"subdomain": "horus-" + secrets.token_hex(3)}) or {}).get("subdomain")
        except CloudflareError as e:
            warn("workers.dev test address: %s" % first(e))
            return None
    if not sub:
        return None
    if create:
        try:
            cf.post("/accounts/%s/workers/scripts/%s/subdomain" % (account, SCRIPT), {"enabled": True, "previews_enabled": False})
        except CloudflareError as e:
            warn("workers.dev test address: %s" % first(e))
            return None
    return "https://%s.%s.workers.dev" % (SCRIPT, sub)


def attached_domains(cf, account, zone):
    out = {}
    try:
        for d in cf.get("/accounts/%s/workers/domains" % account, params={"zone_id": zone["id"]}) or []:
            if d.get("service") == SCRIPT:
                out[d["hostname"]] = "attached"
    except CloudflareError:
        pass
    return out


def step_domains(cf, account, zone, domain, dns_on):
    """A domain already attached stays as it is. Attaching one creates a DNS record, so it needs HORUS_SITE_DNS=on."""
    results = attached_domains(cf, account, zone)
    for host in (domain, "www." + domain):
        if results.get(host) == "attached":
            ok("%s is attached to the site" % host)
            continue
        if not dns_on:
            results[host] = "not attached"
            warn("%s is not attached to the site. Attaching it creates a DNS record, so the deploy left it: set HORUS_SITE_DNS=on in backend/.env, or attach it in the dashboard (Workers & Pages, %s, Settings, Domains & Routes)." % (host, SCRIPT))
            continue
        body = {"zone_id": zone["id"], "hostname": host, "service": SCRIPT, "environment": "production"}
        try:
            try:
                cf.put("/accounts/%s/workers/domains" % account, body)
            except CloudflareError as e:
                msg = " ".join((err.get("message") or "") for err in e.errors).lower()
                if not any(w in msg for w in ("record", "exist", "conflict", "already")):
                    raise
                for rec in cf.get("/zones/%s/dns_records" % zone["id"], params={"name": host, "per_page": 50}) or []:
                    if rec.get("type") in ("A", "AAAA", "CNAME"):
                        cf.delete("/zones/%s/dns_records/%s" % (zone["id"], rec["id"]))
                        ok("removed the %s record of %s that blocked the site (HORUS_SITE_DNS=on)" % (rec.get("type"), host))
                cf.put("/accounts/%s/workers/domains" % account, body)
            results[host] = "attached"
            ok("%s points at the site" % host)
        except CloudflareError as e:
            results[host] = "pending"
            warn("%s: %s (retried on the next run)" % (host, first(e)))
    return results


# ---- versions: what serves now, and going back -----------------------------------------------------------------
def deployments(cf, account, strict=False):
    """(serving, all): Cloudflare lists the deployment serving traffic first. (None, []) if the Worker does not exist
    yet; also when the list cannot be read and strict is off (the deploy then goes ahead but cannot go back by itself)."""
    try:
        deps = (cf.get("/accounts/%s/workers/scripts/%s/deployments" % (account, SCRIPT)) or {}).get("deployments") or []
    except CloudflareError as e:
        if e.status == 404:
            return None, []
        if strict:
            raise
        warn("could not read the Worker's deployments (%s): this deploy cannot go back by itself if the checks fail" % first(e))
        return None, []
    return (deps[0] if deps else None), deps


def main_version(dep):
    """The version that takes the most traffic in a deployment."""
    vs = (dep or {}).get("versions") or []
    return max(vs, key=lambda v: v.get("percentage", 0)).get("version_id") if vs else None


def earlier_version(deps, current):
    """The most recent version deployed before the current one (what `rollback` goes back to)."""
    older = sorted((d for d in deps if main_version(d) and main_version(d) != current), key=lambda d: d.get("created_on") or "", reverse=True)
    return (main_version(older[0]), older[0]) if older else (None, None)


def deploy_version(cf, account, version_id, message):
    """Serve one existing version to all traffic. Its files come back with it; KV, DNS, Email Routing and the
    domains do not change."""
    body = {"strategy": "percentage", "versions": [{"percentage": 100, "version_id": version_id}],
            "annotations": {"workers/message": message[:900]}}
    path = "/accounts/%s/workers/scripts/%s/deployments" % (account, SCRIPT)
    try:
        return cf.post(path, body)
    except CloudflareError as e:
        if "secret" not in " ".join((err.get("message") or "") for err in e.errors).lower():
            raise
        warn("Cloudflare notes that a secret changed since that version; going back anyway (that version keeps its own intake token)")
        return cf.post(path, body, params={"force": "true"})


def when(dep):
    return (dep.get("created_on") or "")[:16].replace("T", " ") + " UTC" if dep and dep.get("created_on") else "an unknown time"


def report_versions(cf, account):
    try:
        dep, deps = deployments(cf, account, strict=True)
    except CloudflareError as e:
        warn("could not read the Worker's deployments: %s" % first(e))
        return
    if not dep:
        ok("the Worker %s has no deployment yet" % SCRIPT)
        return
    current = main_version(dep)
    ok("Cloudflare version %s serves the site, deployed %s" % ((current or "?")[:8], when(dep)))
    target, tdep = earlier_version(deps[1:], current)
    if target:
        ok("~/Horus/deploy-site rollback would go back to version %s, deployed %s" % (target[:8], when(tdep)))


def live_bases(domain, active, domains, test_url):
    return (["https://" + domain] if active and domains.get(domain) == "attached" else []) + ([test_url] if test_url else [])


def wait_for(base, done, seconds=None):
    """Poll /api/health until done(answer) holds or the time is up; returns the last answer."""
    deadline = time.time() + (WAIT_SECONDS if seconds is None else seconds)
    while True:
        h = health(base)
        if done(h) or time.time() >= deadline:
            return h
        time.sleep(POLL_SECONDS)


def go_back(cf, account, previous, before, failures, version):
    """After a deploy whose live checks failed: serve the version that served before it. True if done."""
    say("Going back to the version that served before this deploy")
    for f in failures:
        warn("failed: " + f)
    if not previous:
        warn("Cloudflare has no earlier version of %s to go back to, so this build stays live: fix it and run ~/Horus/deploy-site again" % SCRIPT)
        return False
    try:
        deploy_version(cf, account, previous, "deploy-site: back to the previous version after failed live checks of build %s" % version)
    except CloudflareError as e:
        warn("could not go back (%s): run ~/Horus/deploy-site rollback, or roll back in the Cloudflare dashboard (Workers & Pages, %s, Deployments)" % (first(e), SCRIPT))
        return False
    ok("Cloudflare version %s serves the site again, with its own files; requests stored in the meantime stay in KV" % previous[:8])
    for base, h in before.items():
        if h.get("ok"):
            back = wait_for(base, lambda x, v=h.get("version"): x.get("version") == v)
            (ok if back.get("version") == h.get("version") else warn)("%s serves build %s%s" % (base, back.get("version") or back.get("error"), "" if back.get("version") == h.get("version") else ", not yet build %s as before" % h.get("version")))
    return True


def rollback_mode(cf, account, zone, domain, active, target):
    """~/Horus/deploy-site rollback [VERSION_ID]: serve an earlier version again. Uploads nothing."""
    dep, deps = deployments(cf, account, strict=True)
    current = main_version(dep)
    if not current:
        fail("the Worker %s has no deployment yet, so there is nothing to go back from" % SCRIPT)
    tdep = None
    if not target:
        target, tdep = earlier_version(deps[1:], current)
    if not target:
        fail("Cloudflare lists no earlier version of %s to go back to" % SCRIPT)
    if target == current:
        fail("version %s already serves the site" % target[:8])
    bases = live_bases(domain, active, attached_domains(cf, account, zone), step_workers_dev(cf, account, create=False))
    before = {b: health(b) for b in bases}
    say("Going back")
    deploy_version(cf, account, target, "deploy-site rollback")
    ok("Cloudflare version %s now serves the site, with its own files%s (it was version %s)" % (target[:8], ", as deployed %s" % when(tdep) if tdep else "", current[:8]))
    for base in bases:
        h = wait_for(base, lambda x, v=before[base].get("version"): x.get("ok") and x.get("version") != v)
        (ok if h.get("ok") else warn)("%s %s" % (base, ("serves build %s (it served %s)" % (h.get("version"), before[base].get("version"))) if h.get("ok") else "does not answer (%s)" % h.get("error")))
    say("Done. The stored requests (KV), Email Routing, DNS and the domains were not touched. ~/Horus/deploy-site publishes the current build again.")


# ---- checks on the live site (plain HTTPS GETs, redirects not followed) ------------------------------------
def fetch(url, headers=None, timeout=25):
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPSConnection(u.netloc, timeout=timeout)
    try:
        conn.request("GET", (u.path or "/") + (("?" + u.query) if u.query else ""), headers=dict({"User-Agent": "horus-deploy"}, **(headers or {})))
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def health(base):
    try:
        status, _, body = fetch(base + "/api/health")
        return json.loads(body) if status == 200 else {"ok": False, "error": "HTTP %s" % status}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


def verify(base, files, version):
    """What a visitor gets. Returns the failed checks as (critical, others). A critical failure means visitors get a
    broken site (a home page or the intake API) and makes a deploy go back; the others are reported."""
    critical, others = [], []

    def check(name, cond, detail="", vital=False):
        (ok if cond else warn)(name + ("" if cond else " (%s)" % detail))
        if not cond:
            (critical if vital else others).append(name + " (%s)" % detail)
    try:
        s, h, b = fetch(base + "/")
        check("/ answers in Arabic", s == 200 and b'lang="ar"' in b, "HTTP %s" % s, vital=True)
        check("the pages carry the security headers", "default-src 'self'" in h.get("content-security-policy", ""), "no Content-Security-Policy on /")
        s, h, b = fetch(base + "/en")
        check("/en redirects to /en/", s in (301, 302, 307, 308) and h.get("location", "").endswith("/en/"), "HTTP %s %s" % (s, h.get("location", "")))
        s, h, b = fetch(base + "/en/")
        check("/en/ answers in English", s == 200 and b'lang="en"' in b, "HTTP %s" % s, vital=True)
        s, h, b = fetch(base + "/scope-of-work/")
        check("the old guide address leads to the scope section", s in (301, 302, 307, 308) and h.get("location", "").endswith("/#scope"),
              "HTTP %s %s" % (s, h.get("location", "")))
        s, h, b = fetch(base + "/no-such-page-" + secrets.token_hex(3))
        check("unknown addresses get the 404 page", s == 404 and b"404" in b, "HTTP %s" % s)
        css = next((k for k in files if k.startswith("/assets/") and k.endswith(".css")), None)
        if css:
            s, h, b = fetch(base + css)
            check("assets are cached for a year", s == 200 and "immutable" in h.get("cache-control", ""), "HTTP %s, cache-control %r: the _headers rules were not applied" % (s, h.get("cache-control")))
        clip = next((k for k in files if k.startswith("/media/") and k.endswith(".mp4")), None)
        if clip:
            s, h, b = fetch(base + clip, {"Range": "bytes=0-1"})
            check("clips answer byte ranges (Safari needs them)", s == 206 and h.get("content-range", "").startswith("bytes 0-1/"), "HTTP %s" % s)
        hl = health(base)
        check("the intake API answers (build %s)" % hl.get("version"), bool(hl.get("ok")) and hl.get("version") == version and hl.get("assets") is True and hl.get("storage") is True,
              "got %s, this build is %s" % (hl.get("version") or hl.get("error"), version), vital=True)
    except Exception as e:  # noqa: BLE001
        check("the site answers", False, str(e), vital=True)
    return critical, others


# ---- dry run -------------------------------------------------------------------------------------------------
def dry_run(env):
    say("Horus website: dry run. Nothing is sent to Cloudflare, no token is needed and backend/.env is not written.")
    code = build_site()
    files, skipped = collect()
    domain = (env.get("HORUS_SITE_DOMAIN") or "horushq.ai").strip().lower()
    domain = domain if domain == "horushq.ai" else "the domain set in HORUS_SITE_DOMAIN"  # print no other value from backend/.env
    notify = bool(env.get("HORUS_INTAKE_NOTIFY_EMAIL") or env.get("HORUS_MAIL_USER"))
    say("Files a real run uploads as Workers Static Assets (only new or changed ones are sent)")
    width = max(len(k) for k in files)
    for k, f in files.items():
        print("  %-*s %10s  %s" % (width, k, human(f["size"]), f["type"]))
    total = sum(f["size"] for f in files.values())
    biggest = max(files.items(), key=lambda kv: kv[1]["size"])
    print("  %d files, %s in all; the largest is %s at %s (the limit is 25 MiB a file)" % (len(files), human(total), biggest[0], human(biggest[1]["size"])))
    print("  kept out of the assets: %s" % (", ".join(skipped) or "nothing"))
    say("Worker script")
    print("  worker.js %s (%s gzipped), ES module, compatibility date %s, build %s" % (human(len(code)), human(len(gzip.compress(code))), COMPAT_DATE, local_version()))
    cfg = asset_config()
    say("Asset configuration")
    print("  html_handling %s; not_found_handling %s; run_worker_first %s" % (cfg["html_handling"], cfg["not_found_handling"], ", ".join(cfg["run_worker_first"])))
    print("  _headers: %s" % ("sent with the configuration (%d lines)" % len(cfg["_headers"].splitlines()) if "_headers" in cfg else "none"))
    say("Bindings (names and kinds; values stay in backend/.env)")
    print("  ASSETS        assets: the uploaded files")
    print("  INTAKE        KV namespace '%s': the stored requests (created if missing)" % KV_TITLE)
    print("  SITE_DOMAIN   text: %s" % domain)
    print("  NOTIFY_TO     text: the notification address%s" % ("" if notify else " (none set, so this binding is left out)"))
    print("  INTAKE_TOKEN  secret: the watcher's bearer token (generated into backend/.env on the first real run if missing)")
    print("  NOTIFY        send_email: only if Email Routing is already enabled on %s and the notification address verified" % domain)
    say("Email Routing and DNS")
    print("  HORUS_SITE_EMAIL_ROUTING is %s; HORUS_SITE_DNS is %s." % ("on" if switch(env, "HORUS_SITE_EMAIL_ROUTING") else "off (not set)", "on" if switch(env, "HORUS_SITE_DNS") else "off (not set)"))
    for line in wrap(EMAIL_ROUTING_NOTE, 112):
        print("  " + line)
    say("What a real run does, in order")
    steps = ["checks the token and finds the account and the zone %s (read-only)" % domain,
             "finds or creates the KV namespace %s" % KV_TITLE,
             "reads the zone's MX records and the Email Routing status (read-only)" + ("; with HORUS_SITE_EMAIL_ROUTING=on and only if every MX record is Cloudflare's, enables routing, adds the notification address and forwards intake@ and hello@" if switch(env, "HORUS_SITE_EMAIL_ROUTING") else ""),
             "notes the Worker version serving now and the build the live site reports (read-only)",
             "opens an asset-upload session with the %d-file manifest and uploads the files Cloudflare asks for" % len(files),
             "uploads worker.js with the asset configuration and the bindings above",
             "turns on the workers.dev test address",
             "checks that %s and its www name are attached to the site%s" % (domain, "; attaches them if not, replacing a conflicting A, AAAA or CNAME record" if switch(env, "HORUS_SITE_DNS") else "; leaves them alone if not (no DNS change)"),
             "enforces HTTPS on the zone",
             "waits up to %d seconds for the live site to report this build, then checks it: pages and headers, /en redirect, 404 page, asset cache, clip byte ranges, /api/health version" % WAIT_SECONDS,
             "if a home page or the intake API fails (checked twice), or an address that answered before stops answering, deploys the version that served before this run again, with its files, and stops with an error; KV, Email Routing, DNS and the domains are not part of a version and stay as they are"]
    for i, s in enumerate(steps, 1):
        print("  %d. %s" % (i, s))
    say("Other modes")
    print("  status    read-only: the version serving now, the one a rollback would restore, and the live checks")
    print("  rollback  serves the previous version again, with its files; uploads nothing and changes nothing else")
    print()


def wrap(text, width):
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    return out + ([line] if line else [])


# ---- main ------------------------------------------------------------------------------------------------------
def main(argv):
    args = argv[1:]
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    mode = args[0] if args else "deploy"
    if mode not in ("deploy", "status", "rollback") or len(args) > (2 if mode == "rollback" else 1):
        fail("usage: deploy.py [deploy | status | rollback [VERSION_ID]] [--dry-run]")
    env = read_env()
    if dry:
        return dry_run(env)
    token = env.get("CLOUDFLARE_API_TOKEN")
    if not token:
        fail("no Cloudflare token in backend/.env yet: run ~/Horus/configure-site")
    domain = (env.get("HORUS_SITE_DOMAIN") or "horushq.ai").strip().lower()
    notify_to = env.get("HORUS_INTAKE_NOTIFY_EMAIL") or env.get("HORUS_MAIL_USER")
    routing_on, dns_on = switch(env, "HORUS_SITE_EMAIL_ROUTING"), switch(env, "HORUS_SITE_DNS")
    cf = CF(token)

    say("Horus website: " + {"deploy": "publishing to Cloudflare", "status": "status (read-only)", "rollback": "going back to an earlier version"}[mode])
    step_token(cf)
    account = step_account(cf, env, write=(mode == "deploy"))
    zone = step_zone(cf, account, domain, may_add=(mode == "deploy" and dns_on))
    active = zone.get("status") == "active"
    ok("%s on Cloudflare: %s" % (domain, zone.get("status")))
    if mode == "rollback":
        return rollback_mode(cf, account, zone, domain, active, args[1] if len(args) > 1 else None)

    files, version, notifications = {}, None, False
    previous, before = None, {}
    if mode == "deploy":
        intake_token = env.get("HORUS_INTAKE_TOKEN")
        if not intake_token:
            intake_token = secrets.token_hex(32)
            set_env("HORUS_INTAKE_TOKEN", intake_token)
            ok("generated the intake token and saved it in backend/.env")
        kv_id = step_kv(cf, account)
        email = step_email_routing(cf, account, zone, domain, notify_to) if routing_on else email_status(cf, account, zone, notify_to)
        serving, _ = deployments(cf, account)
        previous = main_version(serving)
        before = {b: health(b) for b in live_bases(domain, active, attached_domains(cf, account, zone), step_workers_dev(cf, account, create=False))}
        if previous:
            ok("Cloudflare version %s serves the site now (deployed %s); the deploy goes back to it if the live checks fail" % (previous[:8], when(serving)))
        say("Building and uploading the site")
        code = build_site()
        files, skipped = collect()
        version = local_version()
        completion = upload_assets(cf, account, files)
        bindings = [{"type": "assets", "name": "ASSETS"},
                    {"type": "kv_namespace", "name": "INTAKE", "namespace_id": kv_id},
                    {"type": "plain_text", "name": "SITE_DOMAIN", "text": domain},
                    {"type": "secret_text", "name": "INTAKE_TOKEN", "text": intake_token}]
        if notify_to:
            bindings.append({"type": "plain_text", "name": "NOTIFY_TO", "text": notify_to})
        if notify_to and email["routing"] and email["verified"]:
            bindings.append({"type": "send_email", "name": "NOTIFY", "destination_address": notify_to})
        try:
            step_upload(cf, account, code, bindings, completion)
            notifications = any(b["type"] == "send_email" for b in bindings)
        except CloudflareError as e:
            if not any(b["type"] == "send_email" for b in bindings):
                fail("upload failed: %s" % e)
            warn("upload with the email binding failed (%s); uploading without it" % first(e))
            bindings = [b for b in bindings if b["type"] != "send_email"]
            try:
                step_upload(cf, account, code, bindings, completion)
            except CloudflareError as e2:
                fail("upload failed: %s" % e2)
        ok("site and intake API uploaded (build %s, %d files)" % (version, len(files)))
        test_url = step_workers_dev(cf, account)
        domains = step_domains(cf, account, zone, domain, dns_on)
        if active:
            step_zone_settings(cf, zone)
    else:
        email = email_status(cf, account, zone, notify_to)
        test_url = step_workers_dev(cf, account, create=False)
        domains = attached_domains(cf, account, zone)
        if (DIST / "worker.js").exists():
            files, _ = collect()
            version = local_version()
        report_versions(cf, account)

    say("Checks")
    site_url, failures, went_back = None, [], False
    for base in live_bases(domain, active, domains, test_url):
        h = wait_for(base, lambda x: x.get("ok") and x.get("version") == version) if mode == "deploy" else health(base)
        if not h.get("ok"):
            warn("%s does not answer yet (%s)%s" % (base, h.get("error", ""), "; certificates can take a few minutes after a domain is attached" if "workers.dev" not in base else ""))
            if before.get(base, {}).get("ok"):
                failures.append("%s answered before the deploy and does not answer now (%s)" % (base, h.get("error", "")))
            continue
        notifications = notifications or bool(h.get("notifications"))
        site_url = site_url or base
        if mode == "deploy" and h.get("version") != version:
            warn("%s still serves build %s after %d seconds, so this build could not be checked there: run ~/Horus/deploy-site status in a few minutes" % (base, h.get("version"), WAIT_SECONDS))
            continue
        if files:
            ok("checking %s against this build" % base)
            critical, _ = verify(base, files, version)
            if critical and mode == "deploy":
                ok("checking %s again in %d seconds before going back" % (base, RECHECK_SECONDS))
                time.sleep(RECHECK_SECONDS)
                critical, _ = verify(base, files, version)
            failures += ["%s: %s" % (base, c) for c in critical] if mode == "deploy" else []
        else:
            ok("%s is live (build %s)" % (base, h.get("version")))
    if mode == "deploy" and failures:
        went_back = go_back(cf, account, previous, before, failures, version)
    if site_url and mode == "deploy":
        set_env("HORUS_SITE_URL", site_url)
        ok("the intake watcher will use %s" % site_url)
    ok("mail for %s is received by: %s" % (domain, mail_owner(email)))
    ok("Email Routing on Cloudflare: %s%s" % ("enabled" if email["routing"] else "not enabled", "; addresses: " + ", ".join(email["rules"]) if email.get("rules") else ""))
    ok("the Worker's notification email: %s" % ("on" if notifications else "off; new requests are still stored and the intake watcher picks them up by polling the request API"))

    todo = []
    if not active:
        ns = zone.get("name_servers") or []
        todo.append("At the registrar, set the nameservers of %s to:\n       %s\n     Cloudflare activates the domain when it sees the change, usually within an hour." % (domain, "\n       ".join(ns) if ns else "(not assigned yet; run this again in a minute)"))
    for host in (domain, "www." + domain):
        if mode == "deploy" and domains.get(host) != "attached" and not dns_on:
            todo.append("Attach %s to the site: in the Cloudflare dashboard (Workers & Pages, %s, Settings, Domains & Routes), or set HORUS_SITE_DNS=on in backend/.env and run this again." % (host, SCRIPT))
    if routing_on and notify_to and email["routing"] and not email["verified"]:
        todo.append("Open the Cloudflare verification email sent to the notification address and click its link; the next run then turns on the Worker's notification email.")
    if mode == "deploy" and failures:
        fail(("The new build was taken off the site: the version before it serves again. " if went_back else "The live checks failed. ")
             + "Going back restores the site and its files only. Fix what failed above, then run ~/Horus/deploy-site again.")
    if todo:
        say("Still needed from you")
        for i, t in enumerate(todo, 1):
            print("  %d. %s" % (i, t))
        print("  Then run ~/Horus/deploy-site again. It is safe to run as often as you like.")
    else:
        say("Nothing more is needed from you." + (" The site is live at https://%s." % domain if site_url == "https://" + domain else ""))


if __name__ == "__main__":
    main(sys.argv)
