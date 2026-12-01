from refcloud.config.env_config import EnvConfig
from refcloud.config.ory_admin import AdminApiUnavailableError, OryAdminApi


class HydraUnavailableError(AdminApiUnavailableError):
    """Hydra's admin API couldn't be reached, or answered with an error"""


class HydraAdmin(OryAdminApi):
    """Hydra's admin API (HYDRA_ADMIN_URL). A researcher's Hydra subject is their Kratos identity ID: the researcher
    UI accepts Hydra's logins with it (app/api/oauth/login)"""

    unavailable_error = HydraUnavailableError

    def __init__(self, base_url=None):
        super().__init__(base_url or EnvConfig().HYDRA_ADMIN_URL, "HYDRA_ADMIN_URL")

    def revoke_sessions(self, subject):
        """Revokes every consent and login session of the subject, so no new passport is issued from them. Revoking
        none is not an error"""
        self.request("DELETE", "/admin/oauth2/auth/sessions/consent", {"subject": subject, "all": "true"})
        self.request("DELETE", "/admin/oauth2/auth/sessions/login", {"subject": subject})
