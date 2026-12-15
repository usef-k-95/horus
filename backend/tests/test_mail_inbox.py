"""Reading the Horus mailbox (MailClient.inbox, fetch, thread and `horus-mail inbox`) from stored sample messages.

The IMAP server is a stand-in that holds the raw messages below (synthetic: an Arabic reply with encoded headers and
base64 parts, an English message with a PDF, an out-of-office reply, an older note, and Horus's own email in Sent). It
answers the commands MailClient sends, the Google extensions only when it announces them, and it fails any attempt to
open a folder read-write or to fetch without PEEK, so the tests also prove that reading never changes the mailbox."""

import json
import shlex
from datetime import datetime, timezone
from email import message_from_bytes, policy

import pytest
from typer.testing import CliRunner

from horus_mail.cli import app, parse_since
from horus_mail.client import MailClient, MailSettings

# ---- the stored messages (raw, as the server holds them) ----

ARABIC_REPLY = """\
From: =?utf-8?b?2YXYr9mK2LEg2KfZhNmF2LTYsdmI2Lk=?= <pm@example.gov>
To: =?utf-8?b?2K3ZiNix2LM=?= <hello@example.org>
Cc: deputy@example.gov
Subject: =?utf-8?b?2LHYrzog2YLYsdin2KHYqtmG2Kcg2YTZhNi02LHZiNi3INin2YTZhdix?=
 =?utf-8?b?2KzYudmK2Kk=?=
Date: Sun, 13 Dec 2026 10:15:00 +0200
Message-ID: <r1@example.gov>
In-Reply-To: <m1@example.org>
References: <tor-1@example.gov> <m1@example.org>
MIME-Version: 1.0
Content-Type: multipart/alternative;
 boundary="===============6307368675109203293=="

--===============6307368675109203293==
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: base64

2LTZg9ix2YvYpyDYudmE2Ykg2KfZhNmF2LDZg9ix2KkuINmG2YjYp9mB2YIg2LnZhNmJINin2KzY
qtmF2KfYuSDZitmI2YUg2KfZhNir2YTYp9ir2KfYoSDYp9mE2LPYp9i52KkgMTAg2LXYqNin2K3Z
i9in2Iwg2YjZhtix2YHZgiDZhNin2K3ZgtmL2Kcg2KjZitin2YbYp9iqINiu2Lcg2KfZhNij2LPY
p9izLgoK2YXYuSDYp9mE2KrYrdmK2KnYjArZhdiv2YrYsSDYp9mE2YXYtNix2YjYuQo=

--===============6307368675109203293==
Content-Type: text/html; charset="utf-8"
Content-Transfer-Encoding: base64
MIME-Version: 1.0

PGRpdiBkaXI9InJ0bCI+PHA+2LTZg9ix2YvYpyDYudmE2Ykg2KfZhNmF2LDZg9ix2KkuINmG2YjY
p9mB2YIg2LnZhNmJINin2KzYqtmF2KfYuSDZitmI2YUg2KfZhNir2YTYp9ir2KfYoSDYp9mE2LPY
p9i52KkgMTAg2LXYqNin2K3Zi9in2Iwg2YjZhtix2YHZgiDZhNin2K3ZgtmL2Kcg2KjZitin2YbY
p9iqINiu2Lcg2KfZhNij2LPYp9izLjwvcD48cD7Zhdi5INin2YTYqtit2YrYqdiMPGJyPtmF2K/Z
itixINin2YTZhdi02LHZiNi5PC9wPjwvZGl2Pgo=

--===============6307368675109203293==--
"""

ENGLISH_ATTACHMENT = """\
From: Data Analyst <analyst@example.gov>
To: hello@example.org
Subject: Data file for the baseline
Date: Sat, 12 Dec 2026 16:40:00 +0000
Message-ID: <d1@example.gov>
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="===============3237525104258645859=="

--===============3237525104258645859==
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit

Dear Horus,

Please find the baseline data attached, as promised in the kickoff meeting.

Best regards,
Data Analyst

--===============3237525104258645859==
Content-Type: application/pdf
Content-Transfer-Encoding: base64
Content-Disposition: attachment; filename="baseline.pdf"
MIME-Version: 1.0

JVBERi0xLjQKJSBiYXNlbGluZQo=

--===============3237525104258645859==--
"""

AUTO_REPLY = """\
From: pm@example.gov
To: hello@example.org
Subject: Automatic reply: Our reading of your brief
Date: Sat, 12 Dec 2026 09:01:00 +0200
Message-ID: <auto-1@example.gov>
Auto-Submitted: auto-replied
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit
MIME-Version: 1.0

I am out of the office until Sunday.
"""

OLDER = """\
From: Requester <requester@example.gov>
To: hello@example.org
Subject: Request for support
Date: Tue, 01 Dec 2026 08:00:00 +0000
Message-ID: <old-1@example.gov>
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit
MIME-Version: 1.0

We would like Horus to look at the SME licensing reform.
"""

ORIGINAL_SENT = """\
From: Horus <hello@example.org>
To: pm@example.gov
Subject: =?utf-8?b?2YLYsdin2KHYqtmG2Kcg2YTZhNi02LHZiNi3INin2YTZhdix2KzYudmK?=
 =?utf-8?q?=D8=A9?=
Date: Sat, 12 Dec 2026 08:30:00 +0200
Message-ID: <m1@example.org>
In-Reply-To: <tor-1@example.gov>
References: <tor-1@example.gov>
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: base64
MIME-Version: 1.0

2YbYsdmB2YIg2YXYsNmD2LHYqSDZhdmI2KzYstipINio2YLYsdin2KHYqtmG2Kcg2YTZhNiq2YPZ
hNmK2YEuCg==
"""

CONTRACT_KEYS = {"id", "message_id", "in_reply_to", "references", "from", "to", "cc", "subject", "date", "has_attachments", "snippet"}


def raw(text: str) -> bytes:
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii")


def stored(google: bool):
    """The messages, the folders they are in (with their UID there) and their server metadata."""
    inbox, everything, sent = "INBOX", ("[Gmail]/All Mail" if google else None), ("[Gmail]/Sent Mail" if google else "Sent")
    rows = [
        (ORIGINAL_SENT, {sent: 7}, "12-Dec-2026 08:30:01 +0200", ["\\Seen"], 1786000000000000005, 1786000000000000001),
        (OLDER, {inbox: 1}, "01-Dec-2026 08:00:05 +0000", ["\\Seen"], 1786000000000000004, 1786000000000000004),
        (AUTO_REPLY, {inbox: 2}, "12-Dec-2026 09:01:09 +0200", [], 1786000000000000003, 1786000000000000003),
        (ENGLISH_ATTACHMENT, {inbox: 3}, "12-Dec-2026 16:40:04 +0000", [], 1786000000000000002, 1786000000000000002),
        (ARABIC_REPLY, {inbox: 4}, "13-Dec-2026 10:15:02 +0200", [], 1786000000000000001, 1786000000000000001),
    ]
    messages = []
    for i, (text, folders, internal, flags, msgid, thrid) in enumerate(rows):
        data = raw(text)
        if everything:
            folders = {**folders, everything: 100 + i}
        messages.append({"raw": data, "message": message_from_bytes(data, policy=policy.default), "folders": folders, "internaldate": datetime.strptime(internal, "%d-%b-%Y %H:%M:%S %z"), "flags": flags, "gm_msgid": msgid, "gm_thrid": thrid})
    folders = {inbox: None, sent: "\\Sent"}
    if everything:
        folders[everything] = "\\All"
    return messages, folders


class FakeIMAP:
    """Answers MailClient's IMAP commands from the stored messages, read-only."""

    google = False
    log: list = []

    def __init__(self, host, port=993, timeout=None):
        assert timeout, "the IMAP connection must carry a timeout"
        assert host == "imap.example.org" and port == 993
        self.messages, self.folders = stored(self.google)
        self.capabilities = ("IMAP4REV1", "X-GM-EXT-1") if self.google else ("IMAP4REV1",)
        self.selected = None

    def login(self, user, password):
        assert (user, password) == ("horus@example.org", "app-password")
        return "OK", [b"signed in"]

    def logout(self):
        return "BYE", [b"bye"]

    def list(self, directory='""', pattern="*"):
        return "OK", [f'(\\\\HasNoChildren{(" " + flag) if flag else ""}) "/" "{name}"'.encode() for name, flag in self.folders.items()]

    def select(self, mailbox="INBOX", readonly=False):
        name = mailbox.strip('"')
        FakeIMAP.log.append(("SELECT", name, readonly))
        assert readonly, "reading must never open a folder read-write"
        if name not in self.folders:
            return "NO", [b"no such folder"]
        self.selected = name
        return "OK", [str(len(self._here())).encode()]

    def _here(self):
        return [m for m in self.messages if self.selected in m["folders"]]

    def _uid(self, m):
        return m["folders"][self.selected]

    def uid(self, command, *args):
        command = command.upper()
        FakeIMAP.log.append(("UID", command, *[str(a) for a in args]))
        if command == "SEARCH":
            found = self._search(" ".join(str(a) for a in args if a is not None))
            return "OK", [" ".join(str(self._uid(m)) for m in found).encode()]
        if command == "FETCH":
            return self._fetch(int(args[0]), args[1])
        raise AssertionError(f"MailClient sent UID {command}: reading must not change the mailbox")

    def _search(self, criteria):
        tokens = shlex.split(criteria)
        found = self._here()
        i = 0
        while i < len(tokens):
            key = tokens[i].upper()
            if key == "ALL":
                i += 1
            elif key == "UNSEEN":
                found, i = [m for m in found if "\\Seen" not in m["flags"]], i + 1
            elif key == "SINCE":
                day = datetime.strptime(tokens[i + 1], "%d-%b-%Y").date()
                found, i = [m for m in found if m["internaldate"].date() >= day], i + 2
            elif key == "UID":
                found, i = [m for m in found if str(self._uid(m)) == tokens[i + 1]], i + 2
            elif key == "HEADER":
                name, value = tokens[i + 1], tokens[i + 2]
                found, i = [m for m in found if value in str(m["message"].get(name) or "")], i + 3
            elif key in ("X-GM-MSGID", "X-GM-THRID"):
                assert self.google, f"{key} sent to a server that does not announce X-GM-EXT-1"
                field = "gm_msgid" if key == "X-GM-MSGID" else "gm_thrid"
                found, i = [m for m in found if str(m[field]) == tokens[i + 1]], i + 2
            else:
                raise AssertionError(f"unexpected search key {key}")
        return sorted(found, key=self._uid)

    def _fetch(self, uid, spec):
        assert "BODY[" not in spec.replace("BODY.PEEK[", ""), "fetching without PEEK would mark the message read"
        m = next((x for x in self._here() if self._uid(x) == uid), None)
        if m is None:
            return "OK", [None]
        meta = f"1 (UID {uid}"
        if "RFC822.SIZE" in spec:
            meta += f" RFC822.SIZE {len(m['raw'])}"
        if "INTERNALDATE" in spec:
            meta += f' INTERNALDATE "{m["internaldate"].strftime("%d-%b-%Y %H:%M:%S %z")}"'
        if "FLAGS" in spec:
            meta += " FLAGS (" + " ".join(m["flags"]) + ")"
        for key, field in (("X-GM-MSGID", "gm_msgid"), ("X-GM-THRID", "gm_thrid")):
            if key in spec:
                assert self.google, f"{key} asked of a server that does not announce X-GM-EXT-1"
                meta += f" {key} {m[field]}"
        literals = []
        if "BODY.PEEK[]" in spec:
            literals.append(("BODY[]", m["raw"]))
        if "BODY.PEEK[HEADER]" in spec:
            head, _, text = m["raw"].partition(b"\r\n\r\n")
            literals += [("BODY[HEADER]", head + b"\r\n\r\n"), ("BODY[TEXT]<0>", text[:20000])]
        if "HEADER.FIELDS" in spec:
            head = m["raw"].partition(b"\r\n\r\n")[0].split(b"\r\n")
            keep = [line for line in head if line.split(b":")[0].upper() in (b"FROM", b"SUBJECT", b"DATE", b"MESSAGE-ID")]
            literals.append(("BODY[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)]", b"\r\n".join(keep) + b"\r\n\r\n"))
        if not literals:
            return "OK", [(meta + ")").encode()]
        out = []
        for n, (name, data) in enumerate(literals):
            out.append(((meta + " " if n == 0 else " ").encode() + f"{name} {{{len(data)}}}".encode(), data))
        out.append(b")")
        return "OK", out


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings()))


@pytest.fixture(params=[False, True], ids=["imap", "google"])
def server(request, monkeypatch):
    """The stand-in server, once as a plain IMAP server and once announcing Google's extensions."""
    FakeIMAP.google = request.param
    FakeIMAP.log = []
    monkeypatch.setattr("imaplib.IMAP4_SSL", FakeIMAP)
    settings = MailSettings(user="horus@example.org", app_password="app-password", from_address="hello@example.org", imap_host="imap.example.org")
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings))
    return FakeIMAP


def client():
    return MailClient(MailSettings.load())


# ---- inbox -------------------------------------------------------------------------------------------

def test_the_inbox_lists_newest_first_with_the_contract_keys(server):
    messages = client().inbox()
    assert [m["message_id"] for m in messages] == ["<r1@example.gov>", "<d1@example.gov>", "<auto-1@example.gov>", "<old-1@example.gov>"]
    for m in messages:
        assert CONTRACT_KEYS <= set(m)
    first = messages[0]
    assert first["subject"] == "رد: قراءتنا للشروط المرجعية"
    assert first["from"] == "مدير المشروع <pm@example.gov>" and first["from_address"] == "pm@example.gov"
    assert first["to"] == ["hello@example.org"] and first["cc"] == ["deputy@example.gov"]
    assert first["date"] == "2026-12-13T08:15:00+00:00"
    assert first["in_reply_to"] == "<m1@example.org>" and first["references"] == ["<tor-1@example.gov>", "<m1@example.org>"]
    assert first["snippet"].startswith("شكرًا على المذكرة. نوافق على اجتماع يوم الثلاثاء") and len(first["snippet"]) <= 200
    assert first["has_attachments"] is False and first["automatic"] is False
    assert first["id"] == (format(1786000000000000001, "x") if server.google else "4")  # Google's own id where offered, else the UID


def test_attachments_and_automatic_replies_are_flagged(server):
    by_id = {m["message_id"]: m for m in client().inbox()}
    data = by_id["<d1@example.gov>"]
    assert data["has_attachments"] is True and data["attachments"] == ["baseline.pdf"] and data["from"] == "Data Analyst <analyst@example.gov>"
    assert by_id["<auto-1@example.gov>"]["automatic"] is True
    assert by_id["<old-1@example.gov>"]["in_reply_to"] is None and by_id["<old-1@example.gov>"]["references"] == []


def test_since_and_limit(server):
    recent = client().inbox(since=datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc))
    assert [m["message_id"] for m in recent] == ["<r1@example.gov>", "<d1@example.gov>"]  # the 09:01 (+02:00) auto-reply is earlier
    search = next(entry for entry in server.log if entry[:2] == ("UID", "SEARCH"))
    assert "SINCE 11-Dec-2026" in " ".join(search)  # the server compares dates only, so ask from the day before
    assert [m["message_id"] for m in client().inbox(limit=2)] == ["<r1@example.gov>", "<d1@example.gov>"]
    naive = client().inbox(since=datetime(2026, 12, 13, 0, 0))  # a naive time is UTC
    assert [m["message_id"] for m in naive] == ["<r1@example.gov>"]
    assert [m["message_id"] for m in client().inbox(unseen=True)] == ["<r1@example.gov>", "<d1@example.gov>", "<auto-1@example.gov>"]


def test_reading_never_changes_the_mailbox(server):
    client().inbox()
    client().fetch("<r1@example.gov>")
    assert all(entry[2] is True for entry in server.log if entry[0] == "SELECT")
    assert {entry[1] for entry in server.log if entry[0] == "UID"} <= {"SEARCH", "FETCH"}


# ---- one message and a conversation ---------------------------------------------------------------------

def test_fetch_by_message_id_uid_or_google_id(server):
    by_mid = client().fetch("<d1@example.gov>")
    assert by_mid["Subject"] == "Data file for the baseline"
    assert client().fetch("r1@example.gov")["Message-ID"] == "<r1@example.gov>"  # the brackets are optional
    assert client().fetch("4")["Message-ID"] == "<r1@example.gov>"  # a UID, in INBOX
    hex_id = format(1786000000000000002, "x")
    if server.google:
        assert client().fetch(hex_id)["Message-ID"] == "<d1@example.gov>"
        assert client().fetch_by_gmail_id(hex_id)["Message-ID"] == "<d1@example.gov>"  # the old form keeps working
    else:
        with pytest.raises(LookupError) as exc:
            client().fetch(hex_id)
        assert "use the Message-ID or the UID" in str(exc.value)
    with pytest.raises(LookupError):
        client().fetch("<nothing@example.gov>")


def test_a_thread_brings_back_both_sides_oldest_first(server):
    conversation = client().thread("<r1@example.gov>")
    assert [m["message_id"] for m in conversation] == ["<m1@example.org>", "<r1@example.gov>"]
    assert conversation[0]["from"] == "Horus <hello@example.org>" and conversation[0]["body"].startswith("نرفق مذكرة موجزة")
    assert "خط الأساس" in conversation[1]["body"]


# ---- the command line -------------------------------------------------------------------------------

def test_horus_mail_inbox_prints_json_and_text(server):
    out = CliRunner().invoke(app, ["inbox", "--json", "--limit", "2"])
    assert out.exit_code == 0, out.output
    rows = json.loads(out.output)
    assert [r["message_id"] for r in rows] == ["<r1@example.gov>", "<d1@example.gov>"] and CONTRACT_KEYS <= set(rows[0])
    text = CliRunner().invoke(app, ["inbox", "--since", "2026-12-12"])
    assert text.exit_code == 0 and "رد: قراءتنا للشروط المرجعية" in text.output and "[attachments: baseline.pdf]" in text.output and "[automatic]" in text.output
    assert "Request for support" not in text.output


def test_horus_mail_fetch_saves_the_text_and_the_attachments(server, tmp_path):
    out = CliRunner().invoke(app, ["fetch", "<d1@example.gov>", "--out", str(tmp_path)])
    assert out.exit_code == 0, out.output
    result = json.loads(out.output)
    assert result["message_id"] == "<d1@example.gov>" and result["subject"] == "Data file for the baseline"
    saved = [p for p in result["attachments"]]
    assert len(saved) == 1 and saved[0].endswith("baseline.pdf") and open(saved[0], "rb").read() == b"%PDF-1.4\n% baseline\n"
    assert "Please find the baseline data attached" in open(result["body"], encoding="utf-8").read()


def test_an_unconfigured_mailbox_is_a_clear_error():
    out = CliRunner().invoke(app, ["inbox"])
    assert out.exit_code == 1 and "mail not configured: HORUS_MAIL_USER" in out.output


@pytest.mark.parametrize("value, expected", [("2026-12-12", datetime(2026, 12, 12, tzinfo=timezone.utc)), ("2026-12-13T09:00:00+02:00", datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc)), ("2026-12-13T07:00:00Z", datetime(2026, 12, 13, 7, 0, tzinfo=timezone.utc))])
def test_since_accepts_dates_and_times(value, expected):
    assert parse_since(value) == expected


def test_since_accepts_an_age():
    now = datetime.now(timezone.utc)
    for value, minutes in (("90m", 90), ("6h", 360), ("2d", 2880)):
        assert abs((now - parse_since(value)).total_seconds() - minutes * 60) < 5
