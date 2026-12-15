#!/usr/bin/env python3
"""Serve web/dist locally the way Cloudflare and the Worker serve it, with a stand-in for the request API.

    python3 web/tools/devserver.py [--port 8790] [--store /some/folder]

What it imitates: html_handling "auto-trailing-slash" (/en -> /en/, /index.html -> /), not_found_handling
"404-page", the Worker's security headers and Content-Security-Policy on pages (so a policy violation shows in the
browser console exactly as it would live), the long cache on /assets/*, and byte ranges on /media/*.
The stand-in API accepts POST /api/requests with the same checks as the Worker (fields, file size and type,
language) and writes each request to --store as <id>.json plus the attached file, so a test can prove what arrived.
GET /api/health, /api/intake/pending and /api/intake/requests/<id>[/file] answer with the bearer token "dev".
Standard library only (python3 3.9+). For local testing only: it is not hardened."""
import argparse
import json
import mimetypes
import random
import re
import string
import sys
import time
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

DIST = Path(__file__).resolve().parent.parent / "dist"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; media-src 'self'; "
       "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
SECURITY = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": CSP}
ALLOWED = {"pdf", "doc", "docx", "txt", "md", "rtf", "odt", "pages", "ppt", "pptx", "xls", "xlsx", "csv", "zip"}
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
TYPES = {".webp": "image/webp", ".woff2": "font/woff2", ".vtt": "text/vtt; charset=utf-8", ".svg": "image/svg+xml",
         ".mp4": "video/mp4", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".html": "text/html; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".xml": "application/xml; charset=utf-8",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".pdf": "application/pdf",
         ".png": "image/png", ".json": "application/json"}
STORE = None


def new_id():
    return "REQ-" + time.strftime("%Y%m%d") + "-" + "".join(random.choice("ABCDEFGHJKMNPQRSTVWXYZ23456789") for _ in range(6))


class Handler(BaseHTTPRequestHandler):
    server_version = "horus-dev"

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s %s\n" % (self.command, fmt % args))

    # ---------------------------------------------------------------- responses
    def send(self, status, body=b"", ctype="text/plain; charset=utf-8", headers=None, page=True):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if page:
            for k, v in SECURITY.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, status=200):
        self.send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def redirect(self, location):
        self.send(307, b"", headers={"Location": location})

    # ---------------------------------------------------------------- GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path.startswith("/api/"):
            return self.api_get(path)
        if ".." in path:
            return self.send(400, b"bad path")
        gone = {"/scope-of-work": "/#scope", "/scope-of-work/": "/#scope", "/en/scope-of-work": "/en/#scope", "/en/scope-of-work/": "/en/#scope"}
        if path in gone:
            return self.redirect(gone[path])
        if path.endswith("/index.html"):
            return self.redirect(path[: -len("index.html")])
        target = DIST / path.lstrip("/")
        if path.endswith("/"):
            target = target / "index.html"
        elif target.is_dir() or (DIST / (path.lstrip("/") + "/index.html")).exists():
            return self.redirect(path + "/")
        if path in ("/worker.js", "/_headers") or not target.is_file():
            return self.send(404, (DIST / "404.html").read_bytes(), TYPES[".html"])
        data = target.read_bytes()
        ctype = TYPES.get(target.suffix, mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        if path.startswith("/assets/"):
            return self.send(200, data, ctype, {"Cache-Control": "public, max-age=31536000, immutable"}, page=False)
        if path.startswith("/media/"):
            return self.ranged(data, ctype)
        return self.send(200, data, ctype, {"Cache-Control": "no-cache"})

    def ranged(self, data, ctype):
        size = len(data)
        base = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=31536000, immutable"}
        m = re.match(r"^bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1) == "":
                start, end = max(0, size - int(m.group(2))), size - 1
            else:
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            if start >= size or start > end:
                return self.send(416, b"", ctype, dict(base, **{"Content-Range": "bytes */%d" % size}))
            return self.send(206, data[start:end + 1], ctype, dict(base, **{"Content-Range": "bytes %d-%d/%d" % (start, end, size)}))
        return self.send(200, data, ctype, base)

    # ---------------------------------------------------------------- the stand-in API
    def authorised(self):
        return (self.headers.get("Authorization") or "") == "Bearer dev"

    def api_get(self, path):
        if path == "/api/health":
            return self.json({"ok": True, "version": "dev", "storage": True, "notifications": False, "assets": True, "domain": "localhost"})
        if not path.startswith("/api/intake/"):
            return self.json({"ok": False, "error": "Not found."}, 404)
        if not self.authorised():
            return self.json({"ok": False, "error": "Unauthorised."}, 401)
        rest = path[len("/api/intake/"):]
        if rest == "pending":
            reqs = [json.loads(p.read_text()) for p in sorted(STORE.glob("REQ-*.json"))]
            return self.json({"ok": True, "requests": [r for r in reqs if r.get("status") == "new"]})
        m = re.match(r"^requests/([A-Z0-9-]+)(/file)?$", rest)
        rec = STORE / ((m.group(1) if m else "x") + ".json")
        if not m or not rec.exists():
            return self.json({"ok": False, "error": "No such request."}, 404)
        r = json.loads(rec.read_text())
        if not m.group(2):
            return self.json({"ok": True, "request": r})
        files = list(STORE.glob(m.group(1) + ".file.*"))
        if not files:
            return self.json({"ok": False, "error": "No file for this request."}, 404)
        return self.send(200, files[0].read_bytes(), "application/octet-stream",
                         {"Content-Disposition": 'attachment; filename="%s"' % r["attachment"]["name"].encode("ascii", "replace").decode()})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path != "/api/requests":
            return self.json({"ok": False, "error": "Not found."}, 404)
        ctype = self.headers.get("Content-Type") or ""
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        fields, upload = {}, None
        if "multipart/form-data" in ctype:
            msg = BytesParser(policy=policy.HTTP).parsebytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + body)
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                payload = part.get_payload(decode=True) or b""
                if part.get_filename() is not None:
                    if payload:
                        upload = (part.get_filename(), part.get_content_type(), payload)
                else:
                    fields[name] = payload.decode("utf-8")
        elif "application/x-www-form-urlencoded" in ctype:
            fields = {k: v[0] for k, v in parse_qs(body.decode("utf-8")).items()}
        else:
            return self.json({"ok": False, "code": "format", "error": "Send the form as multipart/form-data."}, 415)
        f = lambda k: (fields.get(k) or "").strip()  # noqa: E731
        if f("website"):
            return self.json({"ok": True, "id": None})
        kind = "demo" if f("kind") == "demo" else "engagement"
        missing = [k for k, bad in (("name", not f("name")), ("organisation", not f("organisation")),
                                    ("country", kind == "engagement" and not f("country")), ("email", not EMAIL.match(f("email"))),
                                    ("phone", kind == "demo" and len(re.findall(r"\d", f("phone"))) < 7),
                                    ("scope", kind == "engagement" and not upload and not f("scope_text"))) if bad]
        if missing:
            return self.json({"ok": False, "code": "missing", "fields": missing, "error": "Please add " + ", ".join(missing) + "."}, 400)
        lang = f("language").lower().replace("_", "-").split("-")[0] or "ar"
        if lang not in ("ar", "en"):
            return self.json({"ok": False, "code": "language", "error": "The engagement language must be ar or en."}, 400)
        attachment = None
        if upload:
            name, ftype, data = upload
            if len(data) > 15 * 1024 * 1024:
                return self.json({"ok": False, "code": "file_too_large", "error": "Larger than 15 MB."}, 413)
            if name.rsplit(".", 1)[-1].lower() not in ALLOWED:
                return self.json({"ok": False, "code": "file_type", "error": "That file type is not accepted."}, 415)
            attachment = {"name": name, "type": ftype, "size": len(data)}
        rid = new_id()
        record = dict({"id": rid, "kind": kind, "status": "new", "received_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "language": lang, "attachment": attachment, "cf_country": None, "notified": False},
                      **{k: f(k) for k in ("name", "email", "organisation", "country", "phone", "preferred_week", "scope_text", "page")})
        (STORE / (rid + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=2))
        if upload:
            (STORE / ("%s.file.%s" % (rid, upload[0].rsplit(".", 1)[-1]))).write_bytes(upload[2])
        sys.stderr.write("  stored %s: kind=%s language=%s file=%s\n" % (rid, kind, lang, attachment and attachment["name"]))
        return self.json({"ok": True, "id": rid, "kind": kind})


def main():
    global STORE
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--store", default=str(Path.home() / ".horus-site-dev-requests"))
    a = ap.parse_args()
    STORE = Path(a.store)
    STORE.mkdir(parents=True, exist_ok=True)
    print("serving %s on http://localhost:%d (requests stored in %s)" % (DIST, a.port, STORE))
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
