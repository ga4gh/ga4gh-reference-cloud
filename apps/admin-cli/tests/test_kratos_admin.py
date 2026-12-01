"""KratosAdmin against a local HTTP server standing in for Kratos's admin API. Every identity here is made up"""

import http.server
import json
import socket
import threading
import time

import pytest

from refcloud.config import kratos_admin
from refcloud.config.kratos_admin import Identity, KratosAdmin, KratosUnavailableError

IDENTITIES = {
    "full": {"id": "full", "traits": {"email": "ada.example@example.org", "name": {"first": "Ada", "last": "Example"}}},
    "email-only": {"id": "email-only", "traits": {"email": "no.name@example.org"}},
    "odd-name": {"id": "odd-name", "traits": {"email": "odd@example.org", "name": "not an object"}},
}


class StandInKratos(http.server.BaseHTTPRequestHandler):
    paths = []  # every path requested, for the assertions

    def do_GET(self):
        StandInKratos.paths.append(self.path)
        identity_id = self.path.removeprefix("/admin/identities/")
        if identity_id == "slow":
            time.sleep(2)
        if identity_id in IDENTITIES:
            self.answer(200, json.dumps(IDENTITIES[identity_id]))
        elif identity_id == "server-error":
            self.answer(500, '{"error": {"code": 500}}')
        elif identity_id == "not-json":
            self.answer(200, "<html>not kratos</html>")
        elif identity_id == "no-traits":
            self.answer(200, '{"id": "no-traits"}')
        else:
            self.answer(404, '{"error": {"code": 404, "status": "Not Found"}}')

    def answer(self, status, body):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        pass  # keep the test output quiet


@pytest.fixture(scope="module")
def kratos_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandInKratos)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def clear_paths():
    StandInKratos.paths.clear()


def test_an_identity(kratos_url):
    assert KratosAdmin(kratos_url).get_identity("full") == Identity("ada.example@example.org", "Ada", "Example")


def test_names_are_optional(kratos_url):
    # only email is required by the identity schema
    assert KratosAdmin(kratos_url).get_identity("email-only") == Identity("no.name@example.org", "", "")
    assert KratosAdmin(kratos_url).get_identity("odd-name") == Identity("odd@example.org", "", "")


def test_a_missing_identity_is_none(kratos_url):
    assert KratosAdmin(kratos_url).get_identity("nobody") is None


@pytest.mark.parametrize(
    ("identity_id", "reason"),
    [("server-error", "HTTP 500"), ("not-json", "wasn't JSON"), ("no-traits", "no identity traits")],
)
def test_other_answers_mean_unavailable(kratos_url, identity_id, reason):
    with pytest.raises(KratosUnavailableError, match=reason):
        KratosAdmin(kratos_url).get_identity(identity_id)


def test_the_id_is_encoded_into_one_path_segment(kratos_url):
    # an odd user ID can't reach another admin endpoint
    assert KratosAdmin(kratos_url).get_identity("../health/ready?x=1") is None
    assert StandInKratos.paths == ["/admin/identities/..%2Fhealth%2Fready%3Fx%3D1"]


def test_a_trailing_slash_in_the_url(kratos_url):
    assert KratosAdmin(kratos_url + "/").get_identity("full") is not None
    assert StandInKratos.paths == ["/admin/identities/full"]


def test_a_timeout(kratos_url, monkeypatch):
    monkeypatch.setattr(kratos_admin, "TIMEOUT_SECONDS", 0.5)
    with pytest.raises(KratosUnavailableError, match="timed out"):
        KratosAdmin(kratos_url).get_identity("slow")


def test_nothing_listening():
    with socket.socket() as probe:  # a port that was free a moment ago
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(KratosUnavailableError):
        KratosAdmin(f"http://127.0.0.1:{port}").get_identity("full")


def test_never_through_a_proxy(kratos_url, monkeypatch):
    # the admin API's answers hold personal details: a configured proxy must not see them
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    assert KratosAdmin(kratos_url).get_identity("full") is not None


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://kratos:4434", "kratos:4434"])
def test_only_http_urls(url):
    with pytest.raises(ValueError, match="must be an http or https URL"):
        KratosAdmin(url)


def test_the_default_url(monkeypatch):
    monkeypatch.setattr(kratos_admin.EnvConfig(), "KRATOS_ADMIN_URL", "http://kratos:4434/")
    assert KratosAdmin().base_url == "http://kratos:4434"
