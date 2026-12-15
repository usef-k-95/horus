"""horus_mail — the Horus mailbox over provider-neutral IMAP and SMTP: reading the inbox, a conversation or one
message with its attachments and calendar invites; composing (Arabic as right-to-left HTML with a plain-text
alternative) and sending with attachments; parsing .ics invites."""

__all__ = ["MailClient", "MailSettings", "parse_ics", "save_attachments"]

from .client import MailClient, MailSettings, parse_ics, save_attachments  # noqa: E402
