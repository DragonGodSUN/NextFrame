"""Shared TLS verification policy for outbound HTTP requests.

httpx defaults to ``trust_env=True`` and, when ``SSL_CERT_FILE`` is set, uses
*only* that file as the trust store (see ``httpx/_config.py``). Machines that
run a local proxy / MITM tool often export ``SSL_CERT_FILE`` pointing at a
single private root — every public endpoint then fails with
``CERTIFICATE_VERIFY_FAILED ... self-signed certificate in certificate chain``.

:func:`build_ssl_context` keeps the public roots shipped with certifi and adds
any auxiliary bundle from ``NEXTFRAME_CA_BUNDLE`` / ``SSL_CERT_FILE`` on top,
so both direct public APIs and proxied endpoints verify.
"""

from __future__ import annotations

import os
import ssl
from functools import lru_cache

import certifi


def _extra_ca_files() -> list[str]:
    """CA bundles to trust on top of certifi, in priority order."""
    paths: list[str] = []
    for var in ("NEXTFRAME_CA_BUNDLE", "SSL_CERT_FILE"):
        path = os.environ.get(var)
        if path and os.path.isfile(path):
            paths.append(path)
    return paths


@lru_cache(maxsize=1)
def build_ssl_context() -> ssl.SSLContext:
    """TLS context: certifi roots + optional user/proxy CA bundle.

    Pass the result as ``verify=`` to ``httpx.Client`` / ``httpx.AsyncClient``.
    ``trust_env`` still governs proxies; only CA loading is pinned here.
    """
    ctx = ssl.create_default_context(cafile=certifi.where())
    for path in _extra_ca_files():
        try:
            ctx.load_verify_locations(cafile=path)
        except (ssl.SSLError, OSError):
            # A broken auxiliary bundle must not take HTTPS down entirely.
            pass
    return ctx
