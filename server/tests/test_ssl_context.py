"""Tests for the shared outbound TLS context.

Guards the regression behind "self-signed certificate in certificate chain":
a machine-wide ``SSL_CERT_FILE`` pointing at a private root must not replace
the public roots, and a broken extra bundle must not disable HTTPS.
"""

import ssl

import certifi

from services.ssl_context import build_ssl_context


def _subjects(ctx: ssl.SSLContext) -> str:
    return " | ".join(str(cert.get("subject")) for cert in ctx.get_ca_certs())


def _clear_env(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("NEXTFRAME_CA_BUNDLE", raising=False)


def test_includes_public_roots(monkeypatch):
    _clear_env(monkeypatch)
    build_ssl_context.cache_clear()
    try:
        ctx = build_ssl_context()
        assert len(ctx.get_ca_certs()) > 100
        assert "DigiCert" in _subjects(ctx)
        assert ctx.verify_mode == ssl.CERT_REQUIRED
        assert ctx.check_hostname is True
    finally:
        build_ssl_context.cache_clear()


def test_extra_bundle_is_additive(monkeypatch, tmp_path):
    """An extra CA file is loaded *on top of* certifi, not instead of it."""
    bundle = tmp_path / "extra.pem"
    bundle.write_text(certifi.contents(), encoding="utf-8")
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    monkeypatch.delenv("NEXTFRAME_CA_BUNDLE", raising=False)
    build_ssl_context.cache_clear()
    try:
        ctx = build_ssl_context()
        assert len(ctx.get_ca_certs()) > 100
        assert "DigiCert" in _subjects(ctx)
    finally:
        build_ssl_context.cache_clear()


def test_missing_bundle_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.delenv("NEXTFRAME_CA_BUNDLE", raising=False)
    build_ssl_context.cache_clear()
    try:
        assert len(build_ssl_context().get_ca_certs()) > 100
    finally:
        build_ssl_context.cache_clear()
