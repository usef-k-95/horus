"""One small HTTP helper for Google and Zoom: timeouts, retries with back-off, and no surprises in tests.

The `httpx.Client` is injected (tests pass one built on `httpx.MockTransport`); `sleep` is injected too, so
nothing waits in tests. A request is repeated only when repeating is safe: always after 429 (the service did
not process it), and after a network failure or a 5xx only for calls that cannot create a second object."""

from __future__ import annotations

import random
import time
from typing import Any, Callable, Mapping, Optional

import httpx

from .errors import CalendarError

USER_AGENT = "horus-calendar/1.0"
SAFE_METHODS = {"GET", "PUT", "PATCH", "DELETE", "HEAD"}


def default_client() -> httpx.Client:
    """The real network client. Tests replace this function so that no test can reach the network."""
    return httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), headers={"User-Agent": USER_AGENT}, follow_redirects=False)


class Http:
    def __init__(
        self,
        client: Optional[httpx.Client] = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        attempts: int = 4,
        base_delay: float = 1.0,
        max_delay: float = 20.0,
    ) -> None:
        self._client = client
        self.sleep = sleep
        self.attempts = max(1, attempts)
        self.base_delay = base_delay
        self.max_delay = max_delay

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = default_client()
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _delay(self, attempt: int, response: Optional[httpx.Response]) -> Optional[float]:
        """Seconds to wait before the next attempt; None when the service asks for a wait too long to sit through."""
        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        delay += random.uniform(0, delay / 4)
        if response is not None:
            header = response.headers.get("Retry-After")
            if header and header.strip().isdigit():
                asked = int(header.strip())
                if asked > 60:
                    return None
                delay = max(delay, float(asked))
        return delay

    def send(
        self,
        method: str,
        url: str,
        *,
        service: str,
        headers: Optional[Mapping[str, str]] = None,
        params: Optional[Mapping[str, Any]] = None,
        json: Any = None,
        data: Optional[Mapping[str, Any]] = None,
        auth: Optional[tuple[str, str]] = None,
        repeatable: Optional[bool] = None,
        retry_if: Optional[Callable[[httpx.Response], bool]] = None,
    ) -> httpx.Response:
        """Send one request and return the response, whatever its status (callers turn statuses into messages).

        `repeatable` says whether sending the same request twice is harmless; by default it is for every method
        except POST. `retry_if` lets a caller name further retryable answers (Google reports some rate limits as 403)."""
        method = method.upper()
        safe = method in SAFE_METHODS if repeatable is None else repeatable
        kwargs: dict[str, Any] = {"headers": dict(headers or {}), "params": params, "json": json, "data": data}
        if auth:
            kwargs["auth"] = auth
        last: Optional[httpx.Response] = None
        for attempt in range(1, self.attempts + 1):
            try:
                response = self.client.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                if not safe:
                    raise CalendarError(
                        f"The connection to {service} failed while a request was being sent, so it is not known whether {service} processed it ({type(exc).__name__}).",
                        hint="Check the internet connection, then run the same command again: it first looks at what already exists before creating anything.",
                        code="network",
                    ) from exc
                if attempt == self.attempts:
                    raise CalendarError(
                        f"{service} could not be reached after {self.attempts} attempts ({type(exc).__name__}).",
                        hint="Check the internet connection of this Mac and run the same command again.",
                        code="network",
                    ) from exc
                self.sleep(self._delay(attempt, None) or self.max_delay)
                continue
            last = response
            retryable = response.status_code == 429 or (safe and response.status_code >= 500) or bool(retry_if and retry_if(response))
            if not retryable or attempt == self.attempts:
                return response
            delay = self._delay(attempt, response)
            if delay is None:
                return response
            self.sleep(delay)
        assert last is not None
        return last
