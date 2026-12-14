"""Security tests: loopback-only CORS and Host validation.

The backend binds to 127.0.0.1, but that alone does not stop another web page
in the user's browser from talking to it. Two gates close that gap:

* CORS — only loopback origins may read responses. The packaged UI is
  same-origin; the dev frontend runs at http://localhost:5173 or
  http://127.0.0.1:5173.
* Host — only loopback Host names are served. DNS rebinding can make an
  attacker's domain resolve to 127.0.0.1, but the browser still sends the
  attacker's Host header, which is rejected with 403.

These tests pin both gates plus the loopback/dev origins that must keep working.
"""

import pytest
from fastapi.testclient import TestClient

import main
from main import VERSION

HEALTH = "/api/health"
API_HOST = "127.0.0.1:8001"

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://[::1]:5173",
    "https://localhost",
    "http://127.0.0.1",
    # Same-origin packaged UI on the loopback port (browsers send Origin on
    # non-GET requests even when the request is same-origin).
    "http://127.0.0.1:8001",
    "http://localhost:8001",
]

DISALLOWED_ORIGINS = [
    "https://evil.example",
    "http://evil.example:5173",
    "http://localhost.evil.example",
    "http://127.0.0.1.evil.example",
    "http://localhost:5173.evil.example",
    "http://127.0.0.1:5173/",
    "null",
]

ALLOWED_HOSTS = [
    "testserver",
    "TestServer",
    "localhost",
    "localhost:8001",
    "LOCALHOST:8001",
    "127.0.0.1",
    "127.0.0.1:8001",
    "[::1]",
    "[::1]:8001",
]

FORGED_HOSTS = [
    "evil.example",
    "evil.example:8001",
    "localhost.evil.example",
    "127.0.0.1.evil.example",
    "127.0.0.1@evil.example",
    "localhost:8001@evil.example",
    "localhost:notaport",
    "evil.example:8001:80",
    "[::1",
    "[localhost]:8001",
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    """A TestClient whose default Host is ``testserver``.

    Deliberately not used as a context manager: that would run the startup hook
    (global hotkey + floating icon), which tests must not start. Requests still
    pass through the full middleware stack and routing.
    """
    return TestClient(main.app)


@pytest.fixture(autouse=True)
def _no_extra_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts from the loopback-only default allowlist."""
    monkeypatch.delenv("NEXTFRAME_ALLOWED_HOSTS", raising=False)


class TestCorsAllowedOrigins:
    @pytest.mark.parametrize("origin", ALLOWED_ORIGINS)
    def test_loopback_origin_is_echoed(self, client: TestClient, origin: str) -> None:
        resp = client.get(HEALTH, headers={"Origin": origin})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin

    def test_allowed_origin_is_never_wildcarded(self, client: TestClient) -> None:
        """A wildcard would let every site read the response — never emit it."""
        resp = client.get(HEALTH, headers={"Origin": "http://localhost:5173"})
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_dev_frontend_to_dev_backend_combination(self, client: TestClient) -> None:
        """The documented dev setup: UI on localhost:5173, API on 127.0.0.1:8001."""
        resp = client.get(
            HEALTH,
            headers={"Origin": "http://localhost:5173", "Host": API_HOST},
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_allowed_preflight_passes(self, client: TestClient) -> None:
        resp = client.options(
            HEALTH,
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert resp.headers.get("access-control-allow-headers") == "content-type"


class TestCorsDisallowedOrigins:
    @pytest.mark.parametrize("origin", DISALLOWED_ORIGINS)
    def test_simple_request_gets_no_cors_grant(self, client: TestClient, origin: str) -> None:
        # CORS is browser-enforced: the request still reaches the route, but
        # without Access-Control-Allow-Origin the page cannot read the reply.
        resp = client.get(HEALTH, headers={"Origin": origin})
        assert resp.status_code == 200
        assert "access-control-allow-origin" not in resp.headers

    @pytest.mark.parametrize("origin", DISALLOWED_ORIGINS)
    def test_preflight_is_rejected(self, client: TestClient, origin: str) -> None:
        resp = client.options(
            HEALTH,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 400
        assert "access-control-allow-origin" not in resp.headers
        assert resp.text == "Disallowed CORS origin"


class TestNormalRequests:
    def test_health_without_origin_still_works(self, client: TestClient) -> None:
        """Same-origin packaged UI sends no Origin; it must pass untouched."""
        resp = client.get(HEALTH)
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["status"] == "ok"
        assert payload["app"] == "nextframe"
        assert payload["version"] == "0.3.16-beta"
        assert "access-control-allow-origin" not in resp.headers

    def test_version_constant_matches(self) -> None:
        assert VERSION == "0.3.16-beta"


class TestHostValidation:
    @pytest.mark.parametrize("host", ALLOWED_HOSTS)
    def test_loopback_and_test_hosts_are_accepted(self, client: TestClient, host: str) -> None:
        resp = client.get(HEALTH, headers={"Host": host})
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    @pytest.mark.parametrize("host", FORGED_HOSTS)
    def test_forged_host_gets_403_json(self, client: TestClient, host: str) -> None:
        resp = client.get(HEALTH, headers={"Host": host})
        assert resp.status_code == 403
        assert resp.headers["content-type"].startswith("application/json")
        assert resp.json() == {"detail": "Invalid Host header"}

    @pytest.mark.parametrize(
        "path",
        ["/api/health", "/", "/some/static/file.js", "/api/does-not-exist"],
    )
    def test_forged_host_is_rejected_before_routing(
        self, client: TestClient, path: str
    ) -> None:
        """The gate covers the API and the static mount alike, and runs before
        routing — even unknown paths get 403 instead of 404."""
        resp = client.get(path, headers={"Host": "evil.example"})
        assert resp.status_code == 403
        assert resp.json() == {"detail": "Invalid Host header"}

    def test_valid_host_reaches_the_router(self, client: TestClient) -> None:
        """A valid Host on an unknown path gets the normal 404, proving the
        middleware only gates on the Host header."""
        resp = client.get("/api/does-not-exist", headers={"Host": API_HOST})
        assert resp.status_code == 404

    def test_duplicate_host_headers_are_rejected(self, client: TestClient) -> None:
        """Two Host headers are ambiguous (a proxy may read the other one), so
        the request is rejected even when the first one is loopback."""
        resp = client.get(
            HEALTH,
            headers=[("Host", API_HOST), ("Host", "evil.example")],
        )
        assert resp.status_code == 403
        assert resp.json() == {"detail": "Invalid Host header"}

    def test_forged_host_preflight_is_rejected_by_host_gate(self, client: TestClient) -> None:
        """Host validation sits outside CORS, so even a preflight that CORS
        would allow is blocked when the Host is forged."""
        resp = client.options(
            HEALTH,
            headers={
                "Host": "evil.example",
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 403
        assert "access-control-allow-origin" not in resp.headers


class TestAllowedHostsEnvOverride:
    def test_extra_hosts_from_env_are_allowed(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", "my-pc.local, 192.168.1.20:8001")
        for host in ("my-pc.local", "my-pc.local:8001", "192.168.1.20", "192.168.1.20:8001"):
            resp = client.get(HEALTH, headers={"Host": host})
            assert resp.status_code == 200, host

    def test_env_entries_are_case_insensitive_and_trimmed(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", "  My-PC.Local  ")
        resp = client.get(HEALTH, headers={"Host": "my-pc.local:8001"})
        assert resp.status_code == 200

    def test_bracketed_ipv6_extra_host(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", "[fe80::1]:8001")
        resp = client.get(HEALTH, headers={"Host": "[fe80::1]:8001"})
        assert resp.status_code == 200

    def test_env_override_does_not_open_other_hosts(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", "my-pc.local")
        resp = client.get(HEALTH, headers={"Host": "evil.example"})
        assert resp.status_code == 403

    def test_wildcard_is_not_supported(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A careless ``*`` in the env var must not turn into allow-all."""
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", "*")
        resp = client.get(HEALTH, headers={"Host": "evil.example"})
        assert resp.status_code == 403

    def test_empty_env_entries_are_ignored(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("NEXTFRAME_ALLOWED_HOSTS", " , ,")
        resp = client.get(HEALTH, headers={"Host": "evil.example"})
        assert resp.status_code == 403

    def test_without_env_non_loopback_is_rejected(self, client: TestClient) -> None:
        resp = client.get(HEALTH, headers={"Host": "my-pc.local:8001"})
        assert resp.status_code == 403


class TestSplitHost:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("localhost", ("localhost", None)),
            ("LOCALHOST:8001", ("localhost", "8001")),
            ("127.0.0.1:8001", ("127.0.0.1", "8001")),
            ("[::1]", ("::1", None)),
            ("[::1]:8001", ("::1", "8001")),
            ("::1", ("::1", None)),
            ("[::1]:", None),
            ("[::1", None),
            ("[localhost]:8001", None),
            ("localhost:", None),
            ("localhost:abc", None),
            ("localhost:70000", None),
            ("evil.example:8001:80", None),
            ("local host", None),
            ("", None),
            (None, None),
        ],
    )
    def test_parsing(self, value: str | None, expected: tuple[str, str | None] | None) -> None:
        assert main._split_host(value) == expected
