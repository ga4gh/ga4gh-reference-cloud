"""Integration tests (spec 0016, Task 7): the CLI's commands against throwaway services in Docker, started by
Testcontainers: Postgres with core-api's changelog applied by the Liquibase image (as the deployments' migration Job
does), and Kratos and Hydra in memory with the local configs (deploy/local/ory). Run with `uv run pytest -m
integration`; plain `uv run pytest` leaves them out (pyproject.toml). Every identity is made up"""

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from sqlalchemy import create_engine, text
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.network import Network
from testcontainers.core.wait_strategies import HttpWaitStrategy

from refcloud import main
from refcloud.config.database_engine import DatabaseEngine
from refcloud.config.env_config import EnvConfig

REPO = Path(__file__).resolve().parents[4]

# postgres:18.6-alpine, as core-api's integration tests
POSTGRES_IMAGE = "postgres@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b"
# liquibase/liquibase:4.33.0: keep the version in sync with apps/core-api/liquibase/Dockerfile
LIQUIBASE_IMAGE = "liquibase/liquibase@sha256:e116c935ba22b59a22165207f65c268e363269de30bb1fedacff3755c2abaa8c"
# oryd/kratos:v26.2.0 and oryd/hydra:v26.2.0: keep in sync with deploy/local/docker-compose.yml
KRATOS_IMAGE = "oryd/kratos@sha256:2a13bb8d362c7a7ae33bd7c0f5168aee46921f15c916a06346db91c06dc76643"
HYDRA_IMAGE = "oryd/hydra@sha256:ff67c7fb5f95074fa53374d41151713554960504b340cd3f95b09e65deaea2a9"

DATABASE = "refcloudapi"
USERNAME = "refcloudapi"
PASSWORD = "integration"  # noqa: S105 - a throwaway container's

# Data Connect's restricted role, which the changelog grants to (scripts/lib/common.sh creates it locally)
CREATE_READER_ROLE = b"""
CREATE ROLE data_connect_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD 'integration-reader';
"""

# the tables the tests write to; the truncations cascade to the rest
TRUNCATE = text(
    "TRUNCATE dataset, tag, passport_user, compute_platform, data_connect_table_type, data_connect_search CASCADE"
)

# the test connections file: the admin CLI only reads it (platform init and allowlist checks)
CONNECTIONS = """\
ga4gh:
  refcloud:
    compute:
      connections:
        integration-test:
          type: nextflow-funnel-docker
          engine:
            nextflow-executable: nextflow
            nextflow-version: 26.10.5
            nf-ga4gh-version: 1.5.0
          executor:
            tes-url: http://127.0.0.1:9
          storage:
            type: shared-filesystem
            root: runs
          limits:
            max-concurrent-runs: 4
            max-tasks-in-flight: 8
            max-cpu-cores-in-flight: 8
            max-memory-gb-in-flight: 8
            max-task-cpu-cores: 4
            max-task-memory-gb: 4
            max-task-disk-gb: 20
            max-run-duration-seconds: 3600
            default-task-cpu-cores: 1
            default-task-memory-gb: 1
            max-run-inputs-gb: 1
"""


def pytest_collection_modifyitems(items):
    """Every test under tests/integration is an integration test"""
    here = Path(__file__).parent
    for item in items:
        if here in Path(item.fspath).parents:
            item.add_marker(pytest.mark.integration)


def reset_singletons():
    """EnvConfig and DatabaseEngine read the environment once; the next use reads it again"""
    EnvConfig._instance = None
    DatabaseEngine._instance = None


def migrate(network):
    """Applies the changelog with the migration image's command, and waits for it to finish"""
    liquibase = (
        DockerContainer(LIQUIBASE_IMAGE)
        .with_network(network)
        .with_copy_into_container(REPO / "apps/core-api/liquibase/dbchangelog.xml", "/liquibase/dbchangelog.xml")
        .with_env("LIQUIBASE_COMMAND_URL", f"jdbc:postgresql://postgres:5432/{DATABASE}")
        .with_env("LIQUIBASE_COMMAND_USERNAME", USERNAME)
        .with_env("LIQUIBASE_COMMAND_PASSWORD", PASSWORD)
        .with_command("liquibase --changeLogFile=dbchangelog.xml update")
    )
    liquibase.start()
    try:
        status = liquibase.get_wrapped_container().wait(timeout=300)["StatusCode"]
        if status != 0:
            stdout, stderr = liquibase.get_logs()
            raise RuntimeError(f"the changelog didn't apply:\n{stdout.decode()}\n{stderr.decode()}")
    finally:
        liquibase.stop()


@pytest.fixture(scope="session")
def services(tmp_path_factory):
    """Postgres (migrated), Kratos and Hydra, and the environment pointing the CLI at them, for the session"""
    connections = tmp_path_factory.mktemp("compute") / "connections.yml"
    connections.write_text(CONNECTIONS)

    with Network() as network:
        postgres = (
            PostgresContainer(POSTGRES_IMAGE, username=USERNAME, password=PASSWORD, dbname=DATABASE, driver=None)
            .with_network(network)
            .with_network_aliases("postgres")
            .with_copy_into_container(CREATE_READER_ROLE, "/docker-entrypoint-initdb.d/00-data-connect-reader.sql")
        )
        kratos = (
            DockerContainer(KRATOS_IMAGE)
            .with_volume_mapping(str(REPO / "deploy/local/ory/kratos"), "/etc/config/kratos", "ro")
            .with_env("DSN", "memory")
            .with_env("LOG_LEVEL", "warning")
            .with_command("serve -c /etc/config/kratos/kratos.yml --dev --sqa-opt-out")
            .with_exposed_ports(4434)
            .waiting_for(HttpWaitStrategy(4434, "/admin/health/ready").for_status_code(200))
        )
        hydra = (
            DockerContainer(HYDRA_IMAGE)
            .with_volume_mapping(str(REPO / "deploy/local/ory/hydra"), "/etc/config/hydra", "ro")
            .with_env("DSN", "memory")
            .with_env("LOG_LEVEL", "warn")
            .with_command("serve all -c /etc/config/hydra/hydra.yml --dev --sqa-opt-out")
            .with_exposed_ports(4445)
            .waiting_for(HttpWaitStrategy(4445, "/health/ready").for_status_code(200))
        )
        with postgres, kratos, hydra:
            migrate(network)
            environment = {
                "POSTGRES_HOST": postgres.get_container_host_ip(),
                "POSTGRES_PORT": str(postgres.get_exposed_port(5432)),
                "POSTGRES_DB": DATABASE,
                "POSTGRES_USER": USERNAME,
                "POSTGRES_PASSWORD": PASSWORD,
                "KRATOS_ADMIN_URL": f"http://{kratos.get_container_host_ip()}:{kratos.get_exposed_port(4434)}",
                "HYDRA_ADMIN_URL": f"http://{hydra.get_container_host_ip()}:{hydra.get_exposed_port(4445)}",
                "REFCLOUD_COMPUTE_CONNECTIONS_FILE": str(connections),
                "REFCLOUD_BUNDLED_WORKFLOWS_BASE_DIR": str(REPO),
            }
            with pytest.MonkeyPatch.context() as patch:
                for key, value in environment.items():
                    patch.setenv(key, value)
                reset_singletons()
                # the CLI must be pointed at the containers, never the local database or Ory: the tests delete data
                config = EnvConfig()
                assert (config.POSTGRES_PORT, config.KRATOS_ADMIN_URL, config.HYDRA_ADMIN_URL) == (
                    environment["POSTGRES_PORT"],
                    environment["KRATOS_ADMIN_URL"],
                    environment["HYDRA_ADMIN_URL"],
                )
                yield environment
            reset_singletons()


@pytest.fixture
def db(services):
    """A connection to the test database, with every table the tests use emptied first"""
    engine = create_engine(
        f"postgresql+psycopg://{USERNAME}:{PASSWORD}@{services['POSTGRES_HOST']}:{services['POSTGRES_PORT']}/{DATABASE}"
    )
    with engine.connect() as conn:
        conn.execute(TRUNCATE)
        conn.commit()
        yield conn
    engine.dispose()


@pytest.fixture
def kratos(services, db):
    """Kratos's admin API, with every identity deleted first"""
    api = KratosApi(services["KRATOS_ADMIN_URL"])
    for identity in api.request("GET", "/admin/identities?page_size=500"):
        api.request("DELETE", f"/admin/identities/{identity['id']}")
    return api


@pytest.fixture
def refcloud(services):
    """Runs the CLI in-process; returns click's result (exit_code, output)"""

    def run(*args, input=None):
        return CliRunner().invoke(main, list(args), input=input)

    return run


class KratosApi:
    def __init__(self, base_url):
        self.base_url = base_url

    def request(self, method, path, body=None) -> Any:
        """The response's JSON (None for an empty body, e.g. a DELETE's)"""
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310 - the test container's own URL
            self.base_url + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            payload = response.read()
            return json.loads(payload) if payload else None

    def create_identity(self, email, first, last):
        """A researcher's identity, as registration creates it; returns its ID (the researcher's user ID)"""
        identity = self.request(
            "POST",
            "/admin/identities",
            {"schema_id": "default", "traits": {"email": email, "name": {"first": first, "last": last}}},
        )
        return identity["id"]

    def identity_exists(self, identity_id):
        try:
            self.request("GET", f"/admin/identities/{identity_id}")
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            raise
