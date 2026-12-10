import os


class EnvConfig:
    _instance = None

    # set from environment variables (or defaults) in _load_config
    POSTGRES_HOST: str
    POSTGRES_PORT: str
    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    # Kratos's admin API, where visa list-requests looks up who asked and user delete deletes identities. never
    # through the ingress
    KRATOS_ADMIN_URL: str
    # Hydra's admin API, where user delete revokes the user's sessions. never through the ingress
    HYDRA_ADMIN_URL: str

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_config()
        return cls._instance

    def _load_config(self):
        env_keys_defaults = [
            ("POSTGRES_HOST", "127.0.0.1"),
            ("POSTGRES_PORT", "5432"),
            ("POSTGRES_DB", "refcloudapi"),
            ("POSTGRES_USER", "refcloudapi"),
            ("POSTGRES_PASSWORD", "secret"),
            ("KRATOS_ADMIN_URL", "http://127.0.0.1:4434"),
            ("HYDRA_ADMIN_URL", "http://127.0.0.1:4445"),
        ]

        for key, default in env_keys_defaults:
            value = os.environ.get(key, default)
            setattr(self, key, value)
