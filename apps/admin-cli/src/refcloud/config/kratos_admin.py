import urllib.parse
from dataclasses import dataclass

from refcloud.config import ory_admin
from refcloud.config.env_config import EnvConfig
from refcloud.config.ory_admin import AdminApiUnavailableError, OryAdminApi

# kept here too, so tests can shorten it for this client
TIMEOUT_SECONDS = ory_admin.TIMEOUT_SECONDS


@dataclass(frozen=True)
class Identity:
    """A researcher's details from their Kratos identity (traits). Only email is required by the identity schema"""

    email: str
    first_name: str
    last_name: str


class KratosUnavailableError(AdminApiUnavailableError):
    """Kratos's admin API couldn't be reached, or answered with something other than an identity or a 404"""


class KratosAdmin(OryAdminApi):
    """Reads and deletes identities through Kratos's admin API (KRATOS_ADMIN_URL). Identities hold personal details:
    they're only shown in the admin's terminal, never logged or written anywhere"""

    unavailable_error = KratosUnavailableError

    def __init__(self, base_url=None):
        super().__init__(base_url or EnvConfig().KRATOS_ADMIN_URL, "KRATOS_ADMIN_URL")

    def request(self, method, path, query=None, timeout=None):
        return super().request(method, path, query, timeout or TIMEOUT_SECONDS)

    def get_identity(self, identity_id):
        """The identity's details, or None if Kratos has no identity with that ID"""
        status, body = self.request("GET", f"/admin/identities/{_segment(identity_id)}")
        return None if status == 404 else _identity(body)

    def find_identity_by_email(self, email):
        """(identity ID, details) of the identity that logs in with this email (an exact match), or None"""
        _, body = self.request("GET", "/admin/identities", {"credentials_identifier": email})
        if not isinstance(body, list):
            raise KratosUnavailableError("the answer wasn't a list of identities")
        if not body:
            return None
        # login identifiers are unique in Kratos
        return str(body[0].get("id")), _identity(body[0])

    def delete_identity(self, identity_id):
        """Deletes the identity (and with it its sessions); False if it was already gone"""
        status, _ = self.request("DELETE", f"/admin/identities/{_segment(identity_id)}")
        return status != 404


def _segment(value):
    # one path segment: an odd ID can't reach another admin endpoint
    return urllib.parse.quote(str(value), safe="")


def _identity(body):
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
