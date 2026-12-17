"""The ONLY place that touches the network. Everything else receives `http_get` so tests can replace it."""

from __future__ import annotations

import time
import urllib.error
import urllib.request

USER_AGENT = "taki-defterim-prices/1 (data build)"


class SourceError(Exception):
    """A source could not be read (network, HTTP status). Carries no response content."""


def http_get(url: str, timeout: float = 30.0, attempts: int = 3) -> bytes:
    """HTTPS GET with a few retries. Plain http is refused."""
    if not url.startswith("https://"):
        raise SourceError("only https is allowed")
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (https checked above)
                return response.read()
        except urllib.error.HTTPError as error:
            last = error
            if error.code < 500 and error.code != 429:
                break  # 4xx: retrying will not help
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last = error
        if attempt < attempts:
            time.sleep(2 * attempt)
    raise SourceError(f"request failed: {type(last).__name__}")
