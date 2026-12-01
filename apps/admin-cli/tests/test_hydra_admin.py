"""HydraAdmin against a local HTTP server standing in for Hydra's admin API"""

import http.server
import threading

import pytest

from refcloud.config.hydra_admin import HydraAdmin, HydraUnavailableError


class StandInHydra(http.server.BaseHTTPRequestHandler):
    requests = []  # (method, path) of every request, for the assertions
    status = 204

    def do_DELETE(self):
        StandInHydra.requests.append(("DELETE", self.path))
        self.send_response(StandInHydra.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format, *args):
        pass  # keep the test output quiet


@pytest.fixture
def hydra_url():
    StandInHydra.requests = []
    StandInHydra.status = 204
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandInHydra)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_revoking_a_subjects_sessions(hydra_url):
    HydraAdmin(hydra_url).revoke_sessions("aaaaaaaa-0000-4000-8000-000000000001")
    assert StandInHydra.requests == [
        ("DELETE", "/admin/oauth2/auth/sessions/consent?subject=aaaaaaaa-0000-4000-8000-000000000001&all=true"),
        ("DELETE", "/admin/oauth2/auth/sessions/login?subject=aaaaaaaa-0000-4000-8000-000000000001"),
    ]


def test_the_subject_is_encoded(hydra_url):
    HydraAdmin(hydra_url).revoke_sessions("a&all=false#x")
    assert StandInHydra.requests[0] == (
        "DELETE",
        "/admin/oauth2/auth/sessions/consent?subject=a%26all%3Dfalse%23x&all=true",
    )


def test_a_failure(hydra_url):
    StandInHydra.status = 500
    with pytest.raises(HydraUnavailableError, match="HTTP 500"):
        HydraAdmin(hydra_url).revoke_sessions("s")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "hydra:4445"])
def test_only_http_urls(url):
    with pytest.raises(ValueError, match="HYDRA_ADMIN_URL must be an http or https URL"):
        HydraAdmin(url)
