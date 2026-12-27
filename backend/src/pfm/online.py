"""Asking a service on the internet. The user starts every request, and nothing about the user or the data is in it.

Everything else in the application works without a connection.
"""

import ssl
import urllib.parse
import urllib.request
from typing import Any

from pfm.system import trusted_certificates

SECONDS = 30


class _SameSite(urllib.request.HTTPRedirectHandler):
    """A redirection to another site would not be the service that we know."""

    def redirect_request(self, req: urllib.request.Request, *others: Any) -> urllib.request.Request | None:
        new = urllib.parse.urlsplit(others[-1])
        known = urllib.parse.urlsplit(req.full_url)
        return super().redirect_request(req, *others) if (new.scheme, new.netloc) == ("https", known.netloc) else None


def fetch(address: str, *, largest: int, accept: str = "*/*") -> bytes:
    """The answer, or one of the errors of urllib. Certificates are always checked."""
    context = ssl.create_default_context()
    if certificates := trusted_certificates():
        context.load_verify_locations(cadata=certificates)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _SameSite())
    headers = {"User-Agent": "personal-finance-manager", "Accept": accept}
    with opener.open(urllib.request.Request(address, headers=headers), timeout=SECONDS) as answer:  # noqa: S310
        content: bytes = answer.read(largest + 1)
    if len(content) > largest:
        raise ValueError("the answer is too large")
    return content
