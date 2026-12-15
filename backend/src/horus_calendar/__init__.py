"""Horus creates its own meetings and sends the invitations.

Google Meet through Google Calendar, and Zoom; invitations in formal Arabic by default.
The high-level operations live in `horus_calendar.service` (schedule, reschedule, cancel, status, slots);
the command line is `python -m horus_calendar` (console script `horus-calendar`).
What only the founder can do (accounts, keys, the one-time Google sign-in) is in SETUP.md next to this file."""

from .errors import ApprovalRequired, CalendarError, NotConfigured

__all__ = ["ApprovalRequired", "CalendarError", "NotConfigured"]
