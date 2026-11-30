import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from refcloud.config.env_config import EnvConfig

TIMEOUT_SECONDS = 5


@dataclass(frozen=True)
class Identity:
    """A researcher's details from their Kratos identity (traits). Only email is required by the identity schema"""

    email: str
    first_name: str
    last_name: str


class KratosUnavailableError(Exception):
    """Kratos's admin API couldn't be reached, or answered with something other than an identity or a 404"""


class KratosAdmin:
    """Reads identities from Kratos's admin API (KRATOS_ADMIN_URL). Identities hold personal details: they're only
    shown in the admin's terminal, never logged or written anywhere"""

    def __init__(self, base_url=None):
        self.base_url = (base_url or EnvConfig().KRATOS_ADMIN_URL).rstrip("/")
        if urllib.parse.urlsplit(self.base_url).scheme not in ("http", "https"):
            raise ValueError(f"KRATOS_ADMIN_URL must be an http or https URL, not ({self.base_url})")
        # never through a proxy: the admin API is internal, and its answers hold personal details
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get_identity(self, identity_id):
        """The identity's details, or None if Kratos has no identity with that ID"""
        url = f"{self.base_url}/admin/identities/{urllib.parse.quote(str(identity_id), safe='')}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})  # noqa: S310 - scheme checked in __init__
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                body = json.load(response)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise KratosUnavailableError(f"HTTP {e.code}") from e
        except (OSError, http.client.HTTPException) as e:  # URLError (refused, unknown host) and timeouts are OSErrors
            raise KratosUnavailableError(str(getattr(e, "reason", e)) or type(e).__name__) from e
        except ValueError as e:  # not JSON
            raise KratosUnavailableError("the answer wasn't JSON") from e

        traits = body.get("traits") if isinstance(body, dict) else None
        if not isinstance(traits, dict):
            raise KratosUnavailableError("the answer had no identity traits")
        name = traits.get("name")
        if not isinstance(name, dict):
            name = {}
        return Identity(
            email=str(traits.get("email") or ""),
            first_name=str(name.get("first") or ""),
            last_name=str(name.get("last") or ""),
        )
