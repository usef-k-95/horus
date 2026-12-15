"""Composing outbound email (horus_mail.compose and MailClient.send): an Arabic body goes out as right-to-left HTML with
a plain-text alternative, its left-to-right fragments isolated so they cannot scramble; Arabic subjects, display names
and file names are encoded for the wire; English mail stays plain. Every message is parsed back from the bytes that
would be transmitted. Nothing connects to a server."""

import email
import email.policy
import inspect

import pytest

from horus_mail.client import MailClient, MailSettings
from horus_mail.compose import LRI, PDI, RLM, build_message, html_to_text, isolate_plain, ltr_runs, signature_block, to_html

ARABIC = """السيد الدكتور/ مدير المشروع،

تحية طيبة وبعد،

نرفق المذكرة EVD-0142 v2 بحجم 25 MB، ومنهجية تقييم الأثر التنظيمي (Regulatory Impact Assessment) كما اتفقنا.
للتواصل: hello@example.org أو الموقع https://horushq.ai/ar.

وتفضلوا بقبول فائق الاحترام،
حورس"""

ENGLISH = """Dear Dr Example,

Thank you for the terms of reference. A short note with our reading of the brief is attached.

Kind regards,
Horus"""


def wire(message) -> email.message.EmailMessage:
    """The message as transmitted, parsed back."""
    raw = message.as_bytes(policy=email.policy.SMTP)
    assert raw.isascii(), "everything on the wire is ASCII: headers encoded, parts in base64 or quoted-printable"
    return email.message_from_bytes(raw, policy=email.policy.default)


def build(body=ARABIC, **kwargs):
    args = {"sender_name": "حورس", "sender_address": "hello@example.org", "to": ["مدير المشروع <pm@example.gov>"], "subject": "قراءتنا للشروط المرجعية EVD-0142", "body": body}
    args.update(kwargs)
    return build_message(**args)


# ---- the Arabic message -------------------------------------------------------------------------------

def test_an_arabic_body_is_multipart_alternative_with_rtl_html_and_plain_text():
    message = wire(build())
    assert message.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in message.iter_parts()] == ["text/plain", "text/html"]  # plain first, HTML preferred
    plain, html = message.get_body(("plain",)), message.get_body(("html",))
    for part in (plain, html):
        assert part.get_content_charset() == "utf-8" and part["Content-Transfer-Encoding"] == "base64"
    markup = html.get_content()
    assert markup.startswith("<!DOCTYPE html>") and '<html lang="ar" dir="rtl">' in markup
    assert 'style="direction:rtl;text-align:right;font-family:' in markup and "'Geeza Pro'" in markup and "'Noto Naskh Arabic'" in markup
    assert markup.count('<p dir="rtl"') >= 4
    for marketing in ("<img", "<table", "background", "<style", "<h1", "<ul"):
        assert marketing not in markup  # it should look like a person's email


def test_left_to_right_fragments_are_isolated_in_the_html():
    markup = wire(build()).get_body(("html",)).get_content()
    assert '<span dir="ltr">EVD-0142 v2</span>' in markup
    assert '<span dir="ltr">25 MB</span>' in markup
    assert '<span dir="ltr">(Regulatory Impact Assessment)</span>' in markup
    assert '<a href="mailto:hello@example.org" dir="ltr">hello@example.org</a>' in markup
    assert '<a href="https://horushq.ai/ar" dir="ltr">https://horushq.ai/ar</a>.' in markup  # the sentence's full stop stays outside the link


def test_left_to_right_fragments_that_would_scramble_are_isolated_in_the_plain_text():
    text = wire(build()).get_body(("plain",)).get_content()
    assert f"{LRI}EVD-0142 v2{PDI}" in text and f"{LRI}25 MB{PDI}" in text and f"{LRI}(Regulatory Impact Assessment){PDI}" in text
    assert "hello@example.org" in text and f"{LRI}hello" not in text  # addresses and links stay bare so every program can click them
    assert "https://horushq.ai/ar." in text and f"{LRI}https" not in text
    assert text.count(LRI) == text.count(PDI)


def test_arabic_headers_and_names_are_encoded_and_read_back():
    message = build(cc=[("المستشار القانوني", "legal@example.gov")])
    raw = message.as_bytes(policy=email.policy.SMTP).decode("ascii")
    head = raw.split("\r\n\r\n", 1)[0]
    assert "=?utf-8?" in head.lower() and "pm@example.gov" in head  # RFC 2047 encoded words; the address itself stays readable
    back = wire(message)
    assert back["Subject"] == "قراءتنا للشروط المرجعية EVD-0142"
    assert back["From"].addresses[0].display_name == "حورس" and back["From"].addresses[0].addr_spec == "hello@example.org"
    assert back["To"].addresses[0].display_name == "مدير المشروع"
    assert back["Cc"].addresses[0].display_name == "المستشار القانوني"


def test_an_attachment_keeps_its_arabic_file_name(tmp_path):
    pdf = tmp_path / "DEL-001_v1.pdf"
    pdf.write_bytes(b"%PDF-1.4\n% test\n")
    message = wire(build(attachments=[(pdf, "مذكرة الاجتماع الافتتاحي.pdf")]))
    assert message.get_content_type() == "multipart/mixed"
    body, attachment = list(message.iter_parts())
    assert body.get_content_type() == "multipart/alternative"
    assert attachment.get_content_type() == "application/pdf" and attachment.get_filename() == "مذكرة الاجتماع الافتتاحي.pdf"
    assert attachment.get_content() == b"%PDF-1.4\n% test\n"
    with pytest.raises(ValueError):
        build(attachments=[tmp_path / "missing.pdf"])


def test_a_line_that_starts_with_latin_still_aligns_right():
    text = isolate_plain("EVD-0142 هو الدليل الأساسي في هذه المذكرة")
    assert text.startswith(RLM)
    assert isolate_plain("English only stays exactly as written (EVD-0142 v2)") == "English only stays exactly as written (EVD-0142 v2)"


@pytest.mark.parametrize(
    "line, runs",
    [
        ("المرجع (EVD-0142 للتفاصيل", ["EVD-0142"]),  # an unmatched bracket belongs to the Arabic sentence
        ("انظر الملحق (أ) للتفاصيل", []),  # an Arabic letter in brackets is no left-to-right run
        ("نمو بنسبة 3.5% سنويًا", ["3.5%"]),
        ("الهاتف +20 2 0000 0000 للاستفسار", ["+20 2 0000 0000"]),
        ("راجع https://horushq.ai/ar، ثم أكد", ["https://horushq.ai/ar"]),
        ("حسب منهجية (Regulatory Impact Assessment) المعتمدة", ["(Regulatory Impact Assessment)"]),
    ],
)
def test_left_to_right_runs(line, runs):
    assert [line[a:b] for a, b in ltr_runs(line)] == runs


def test_an_english_paragraph_inside_an_arabic_letter_reads_left_to_right():
    markup = to_html("تحية طيبة وبعد،\n\nThe annex is in English: see section 2.\n\nمع التحية", lang="ar", direction="rtl")
    assert '<p dir="ltr" style="margin:0 0 14px 0;direction:ltr;text-align:left;">The annex is in English: see section 2.</p>' in markup
    escaped = to_html("نص <script>تجربة</script> & رموز")
    assert "<script>" not in escaped and "&lt;" in escaped and "&amp; رموز" in escaped


def test_the_signature_is_the_last_block_of_the_html():
    markup = to_html("تحية طيبة وبعد،\n\nنص الرسالة.", signature=signature_block("ar", address="hello@example.org"))
    assert markup.rstrip().endswith("</div>\n</body>\n</html>")
    last = markup.split("<p ")[-1]
    assert "حورس" in last and "وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي" in last
    assert '<a href="mailto:hello@example.org" dir="ltr">hello@example.org</a> | <span dir="ltr">example.org</span>' in last
    assert 'margin:22px 0 14px 0' in last


# ---- English and the switches ----------------------------------------------------------------------------

def test_english_mail_stays_plain_and_clean():
    message = wire(build(body=ENGLISH, subject="Our reading of your brief", sender_name="Horus", to=["pm@example.gov"]))
    assert message.get_content_type() == "text/plain" and not message.is_multipart()
    assert message["Content-Transfer-Encoding"] == "7bit"
    text = message.get_content()
    assert text.replace("\r\n", "\n").strip() == ENGLISH and all(ch not in text for ch in (LRI, PDI, RLM))
    assert message["From"] == "Horus <hello@example.org>" and message["Message-ID"].endswith("@example.org>")  # the sender's domain, never this machine's name


def test_html_false_forces_plain_and_a_given_html_is_used_as_is():
    plain = wire(build(html=False))
    assert plain.get_content_type() == "text/plain" and f"{LRI}25 MB{PDI}" in plain.get_content()
    given = wire(build(body=ENGLISH, html="<p>Given</p>"))
    assert given.get_content_type() == "multipart/alternative" and given.get_body(("html",)).get_content().strip() == "<p>Given</p>"


def test_threading_blind_copies_and_protected_headers():
    message = build(body=ENGLISH, bcc=["operator@example.net", "pm@example.gov"], in_reply_to="<b@example.gov>", references=["<a@example.gov>", "<b@example.gov>"], headers={"X-Horus-Communication": "COM-004"})
    assert message["Bcc"] == "operator@example.net"  # a recipient already in To is not blind-copied again
    assert message["In-Reply-To"] == "<b@example.gov>" and message["References"] == "<a@example.gov> <b@example.gov>"
    assert message["X-Horus-Communication"] == "COM-004"
    with pytest.raises(ValueError):
        build(headers={"From": "someone@else.example"})
    with pytest.raises(ValueError):
        build(to=["not an address"])
    with pytest.raises(ValueError):
        build(to=[])


def test_html_to_text_reads_an_incoming_html_email():
    assert html_to_text("<html><head><style>p{}</style></head><body><p>سطر أول</p><p>Second&nbsp;line<br>third</p></body></html>") == "سطر أول\nSecond line\nthird"


# ---- the client keeps its contract ------------------------------------------------------------------------

def test_mail_client_send_keeps_its_positional_signature():
    params = list(inspect.signature(MailClient.send).parameters.values())
    assert [p.name for p in params[:4]] == ["self", "to", "subject", "body"]
    assert all(p.kind == p.KEYWORD_ONLY for p in params[4:])
    assert {"cc", "html", "attachments", "in_reply_to", "bcc", "headers", "references", "reply_to"} <= {p.name for p in params[4:]}


class RecordingSMTP:
    instances: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.calls = host, port, []
        RecordingSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, message):
        self.calls.append(("send", message))


def test_send_uses_tls_on_465_and_starttls_elsewhere(monkeypatch):
    RecordingSMTP.instances = []
    monkeypatch.setattr("smtplib.SMTP_SSL", RecordingSMTP)
    monkeypatch.setattr("smtplib.SMTP", RecordingSMTP)
    settings = MailSettings(user="horus@example.org", app_password="app-password", from_name="Horus", from_address="hello@example.org", smtp_host="smtp.example.org")
    message_id = MailClient(settings).send(["pm@example.gov"], "Subject", ENGLISH)  # the positional form other packages use
    first = RecordingSMTP.instances[-1]
    assert (first.host, first.port) == ("smtp.example.org", 465) and "starttls" not in first.calls
    sent = first.calls[-1][1]
    assert message_id == sent["Message-ID"] and sent["From"] == "Horus <hello@example.org>"
    settings.smtp_port = 587
    MailClient(settings).send(["pm@example.gov"], "Subject", ENGLISH, cc=["a@example.gov"], bcc=["operator@example.net"])
    assert RecordingSMTP.instances[-1].calls[0] == "starttls" and RecordingSMTP.instances[-1].port == 587
    with pytest.raises(RuntimeError) as exc:
        MailClient(MailSettings()).send(["pm@example.gov"], "Subject", ENGLISH)
    assert "HORUS_MAIL_USER" in str(exc.value) and "never the account password" in str(exc.value)
