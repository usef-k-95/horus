"""Errors that a non-technical operator can act on: what happened, then what to do."""

from __future__ import annotations

from typing import Any, Optional


class CalendarError(Exception):
    """`message` says what happened in plain words; `hint` says what to do next.

    `code` is a short stable word for programs (the command line prints it in its JSON output)."""

    def __init__(self, message: str, *, hint: Optional[str] = None, code: str = "error", detail: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.code = code
        self.detail = detail

    def __str__(self) -> str:
        return f"{self.message} What to do: {self.hint}" if self.hint else self.message

    def as_dict(self) -> dict:
        out: dict = {"code": self.code, "message": self.message}
        if self.hint:
            out["what_to_do"] = self.hint
        if self.detail is not None:
            out["detail"] = self.detail
        return out


class NotConfigured(CalendarError):
    """A credential or setting is missing. Nothing was attempted."""

    def __init__(self, message: str, *, hint: Optional[str] = None, detail: Any = None) -> None:
        super().__init__(message, hint=hint, code="not_configured", detail=detail)


class ApprovalRequired(CalendarError):
    """The engagement's autonomy level asks for the Supervisor's approval first. Nothing was created or sent."""

    def __init__(self, message: str, *, approval_id: Optional[str] = None, hint: Optional[str] = None, code: str = "approval_required") -> None:
        super().__init__(message, hint=hint, code=code, detail={"approval": approval_id} if approval_id else None)
        self.approval_id = approval_id
