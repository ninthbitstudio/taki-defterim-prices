"""The ONLY place that touches the network. Everything else receives `http_get` so tests can replace it."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

USER_AGENT = "taki-defterim-prices/1 (data build)"


MAX_RESPONSE_BYTES = 20 * 1024 * 1024  # the largest source (the ECB history zip) is well below this


class SourceError(Exception):
    """A source could not be read (network, HTTP status). Carries no response content."""


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """Refuses redirects to anything but https."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if urlsplit(newurl).scheme != "https":
            raise SourceError("redirect to a non-https address refused")  # not retried: it will not change
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsOnlyRedirects)


def http_get(url: str, timeout: float = 30.0, attempts: int = 3) -> bytes:
    """HTTPS GET with a few retries. Plain http is refused."""
    if not url.startswith("https://"):
        raise SourceError("only https is allowed")
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with _OPENER.open(request, timeout=timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise SourceError("response too large")  # not retried: a bigger answer will not shrink
            return body
        except urllib.error.HTTPError as error:
            last = error
            if error.code < 500 and error.code != 429:
                break  # 4xx: retrying will not help
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last = error
        if attempt < attempts:
            time.sleep(2 * attempt)
    raise SourceError(f"request failed: {type(last).__name__}")
