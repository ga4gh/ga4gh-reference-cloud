"""What the admin CLI's Ory admin API clients (Kratos, Hydra) share: http or https only, never through a proxy (the
admin APIs are internal, and their answers hold personal details), a timeout, and failures as one exception"""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 5


class AdminApiUnavailableError(Exception):
    """An admin API couldn't be reached, or answered with something the client doesn't expect"""


class OryAdminApi:
    unavailable_error = AdminApiUnavailableError

    def __init__(self, base_url, setting):
        self.base_url = base_url.rstrip("/")
        if urllib.parse.urlsplit(self.base_url).scheme not in ("http", "https"):
            raise ValueError(f"{setting} must be an http or https URL, not ({self.base_url})")
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(self, method, path, query=None, timeout=None):
        """(status, parsed JSON body or None) for a 2xx or 404 answer. Anything else raises unavailable_error"""
        url = f"{self.base_url}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        request = urllib.request.Request(url, method=method, headers={"Accept": "application/json"})  # noqa: S310 - scheme checked in __init__
        try:
            with self._opener.open(request, timeout=timeout or TIMEOUT_SECONDS) as response:
                status, body = response.status, response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, None
            raise self.unavailable_error(f"HTTP {e.code}") from e
        except (OSError, http.client.HTTPException) as e:  # URLError (refused, unknown host) and timeouts are OSErrors
            raise self.unavailable_error(str(getattr(e, "reason", e)) or type(e).__name__) from e
        if not body:
            return status, None
        try:
            return status, json.loads(body)
        except ValueError as e:  # not JSON
            raise self.unavailable_error("the answer wasn't JSON") from e
