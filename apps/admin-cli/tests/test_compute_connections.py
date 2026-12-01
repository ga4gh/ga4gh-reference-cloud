"""The compute connections file (connections.yml, shared with core-api), as the admin CLI reads it"""

from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from refcloud.config.compute_connections import (
    CONNECTIONS_FILE_ENV,
    ConnectionLimits,
    ConnectionsFileError,
    load_connections,
)

# the file local mode and core-api use (tests run from apps/admin-cli)
LOCAL_CONNECTIONS_FILE = Path(__file__).resolve().parents[3] / "deploy/local/compute/connections.yml"


def limits(**overrides):
    values = {
        "max-concurrent-runs": 2,
        "max-task-cpu-cores": 4,
        "max-task-memory-gb": 7.5,
        "max-task-disk-gb": 20,
        "max-run-duration-seconds": 3600,
    }
    values.update(overrides)
    return {name: value for name, value in values.items() if value is not None}


@pytest.fixture
def connections_file(tmp_path, monkeypatch):
    """Writes {key: connection} as a connections file and points the CLI at it"""
    path = tmp_path / "connections.yml"
    monkeypatch.setenv(CONNECTIONS_FILE_ENV, str(path))

    def write(connections):
        path.write_text(yaml.safe_dump({"ga4gh": {"refcloud": {"compute": {"connections": connections}}}}))

    return write


def test_a_connection(connections_file):
    budget = limits(**{"monthly-core-hours-budget": 10})
    connections_file({"local": {"type": "nextflow-funnel-docker", "limits": budget}})

    connection = load_connections()["local"]

    assert connection.type == "nextflow-funnel-docker"
    assert connection.limits == ConnectionLimits(2, 4, Decimal("7.5"), Decimal("20"), 3600, Decimal("10"))
    assert (connection.workflow_type, connection.workflow_type_version) == ("NFL", "DSL2")


def test_the_budget_is_optional(connections_file):
    connections_file({"k8s": {"type": "nextflow-funnel-kubernetes", "limits": limits()}})
    assert load_connections()["k8s"].limits.monthly_core_hours_budget is None


def test_no_file_means_no_connections(tmp_path, monkeypatch):
    # as in core-api: compute is off
    monkeypatch.setenv(CONNECTIONS_FILE_ENV, str(tmp_path / "missing.yml"))
    assert load_connections() == {}


@pytest.mark.parametrize("content", ["", "ga4gh: {}\n", "ga4gh:\n  refcloud:\n    compute:\n      connections:\n"])
def test_an_empty_file_means_no_connections(tmp_path, monkeypatch, content):
    path = tmp_path / "connections.yml"
    path.write_text(content)
    monkeypatch.setenv(CONNECTIONS_FILE_ENV, str(path))
    assert load_connections() == {}


def test_an_unknown_type(connections_file):
    connections_file({"x": {"type": "cromwell-tesk", "limits": limits()}})
    with pytest.raises(ConnectionsFileError, match=r"connection \(x\) has unknown type \(cromwell-tesk\)"):
        load_connections()


def test_a_missing_limit(connections_file):
    connections_file({"x": {"type": "nextflow-funnel-docker", "limits": limits(**{"max-task-disk-gb": None})}})
    with pytest.raises(ConnectionsFileError, match=r"connection \(x\) is missing limits.max-task-disk-gb"):
        load_connections()


@pytest.mark.parametrize(
    ("name", "value"),
    [("max-concurrent-runs", 1.5), ("max-task-memory-gb", "lots"), ("monthly-core-hours-budget", "x")],
)
def test_an_invalid_limit(connections_file, name, value):
    connections_file({"x": {"type": "nextflow-funnel-docker", "limits": limits(**{name: value})}})
    with pytest.raises(ConnectionsFileError, match=rf"connection \(x\) has an invalid limits.{name} \({value}\)"):
        load_connections()


def test_the_local_connections_file_parses(monkeypatch):
    monkeypatch.setenv(CONNECTIONS_FILE_ENV, str(LOCAL_CONNECTIONS_FILE))
    assert "nextflow-funnel-docker-local" in load_connections()
