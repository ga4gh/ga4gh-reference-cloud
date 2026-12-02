"""The curated datasets: their configuration, their status in the database, and when onboarding may run"""

import copy

import pytest
from click.testing import CliRunner

from refcloud import main
from refcloud.config import constants
from refcloud.handlers.dataset.curated import (
    INITIALIZED,
    NOT_INITIALIZED,
    ONBOARDED,
    ONBOARDING_INCOMPLETE,
    curated_dataset_status,
)
from refcloud.handlers.dataset.curated.onboard import require_initialized

# the refget conformance set has two data connect tables (drs_object, refget_sequence), so it can be half onboarded
REFGET = "ga4gh_refget_sequences_v2_conformance"
GENOMES = "aws_opendata_registry_1000_genomes"


@pytest.fixture
def curated(fake_database):
    fake_database.install(
        "refcloud.handlers.dataset.curated.list",
        "refcloud.handlers.dataset.curated.onboard",
    )
    return fake_database


def in_database(engine, objects=0, tables=()):
    engine.get_dataset_by_id.return_value = object()
    engine.count_drs_objects.return_value = objects
    engine.get_data_connect_table_types.return_value = set(tables)


@pytest.mark.parametrize(
    ("dataset_row", "objects", "tables", "status"),
    [
        (False, 0, (), NOT_INITIALIZED),
        (True, 0, (), INITIALIZED),
        # objects loaded, but the tables (registered last) aren't: still running, or failed
        (True, 4, (), ONBOARDING_INCOMPLETE),
        (True, 4, ("drs_object",), ONBOARDING_INCOMPLETE),
        # a table without objects is still incomplete
        (True, 0, ("drs_object",), ONBOARDING_INCOMPLETE),
        (True, 4, ("drs_object", "refget_sequence"), ONBOARDED),
        # a registered table that isn't configured (any more) doesn't count
        (True, 4, ("drs_object", "refget_sequence", "datasets"), ONBOARDED),
    ],
)
def test_status(curated, dataset_row, objects, tables, status):
    if dataset_row:
        in_database(curated, objects, tables)
    else:
        curated.get_dataset_by_id.return_value = None

    result = curated_dataset_status(curated, REFGET)

    assert result.status == status
    assert result.drs_objects == objects
    assert result.configured_data_connect_tables == 2
    assert result.data_connect_tables == len(set(tables) & {"drs_object", "refget_sequence"})


def test_not_initialized_does_not_query_further(curated):
    curated.get_dataset_by_id.return_value = None
    curated_dataset_status(curated, REFGET)
    curated.count_drs_objects.assert_not_called()


def test_onboarding_runs_only_on_an_initialized_dataset(curated):
    in_database(curated)
    require_initialized(curated, REFGET)  # no exit


@pytest.mark.parametrize(
    ("objects", "tables", "message"),
    [
        (None, (), "run 'refcloud dataset curated init -d ga4gh_refget_sequences_v2_conformance' first"),
        (4, ("drs_object", "refget_sequence"), "is already onboarded (4 drs objects)"),
        (4, ("drs_object",), "is partially onboarded (4 drs objects, 1 of 2 data connect tables)"),
    ],
)
def test_onboarding_refuses_a_dataset_with_data(curated, capsys, objects, tables, message):
    if objects is None:
        curated.get_dataset_by_id.return_value = None
    else:
        in_database(curated, objects, tables)

    with pytest.raises(SystemExit) as exit_info:
        require_initialized(curated, REFGET)

    assert exit_info.value.code == 1
    output = capsys.readouterr().out
    assert message in output
    if objects is not None:
        assert "refcloud dataset reset -d ga4gh_refget_sequences_v2_conformance" in output


def test_list_shows_every_curated_dataset_and_its_status(curated):
    def dataset(dataset_id):
        return object() if dataset_id == REFGET else None

    curated.get_dataset_by_id.side_effect = dataset
    curated.count_drs_objects.return_value = 4
    curated.get_data_connect_table_types.return_value = {"drs_object", "refget_sequence"}

    result = CliRunner().invoke(main, ["dataset", "curated", "list"])

    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].split() == "DATASET ID NAME VISA ID STATUS DRS OBJECTS DATA CONNECT TABLES".split()
    genomes = next(line for line in lines if line.startswith(GENOMES))
    refget = next(line for line in lines if line.startswith(REFGET))
    assert "ga4gh_visa:aws_opendata_registry_1000_genomes" in genomes
    assert "not initialized" in genomes and genomes.rstrip().endswith("0/1")
    # the refget set is open: no visa
    assert " none " in refget and "onboarded" in refget and refget.rstrip().endswith("2/2")


# ---- the configuration's validation


@pytest.fixture
def datasets(monkeypatch):
    """A copy of CURATED_DATASETS to break, restored after the test"""
    copied = copy.deepcopy(constants.CURATED_DATASETS)
    monkeypatch.setattr(constants, "CURATED_DATASETS", copied)
    return copied


def test_the_shipped_configuration_is_valid():
    assert constants.validate_curated_datasets() == []


def test_dataset_ids_must_be_snake_case(datasets):
    datasets["Bad-Id"] = copy.deepcopy(datasets[REFGET])
    datasets["Bad-Id"]["dataset"]["id"] = "Bad-Id"
    errors = constants.validate_curated_datasets()
    assert any("dataset id (Bad-Id) must be lowercase snake case" in error for error in errors)


def test_the_dataset_id_must_match_its_key(datasets):
    datasets[REFGET]["dataset"]["id"] = "something_else"
    assert constants.validate_curated_datasets() == [
        f"dataset id (something_else) does not match its CURATED_DATASETS key ({REFGET})"
    ]


def test_the_visa_id_follows_the_dataset_id(datasets):
    datasets[GENOMES]["visa"]["id"] = "ga4gh_visa:wrong"
    assert constants.validate_curated_datasets() == [f"visa id (ga4gh_visa:wrong) must be ga4gh_visa:{GENOMES}"]


def test_table_types_must_be_seeded_and_unique(datasets):
    datasets[REFGET]["data_connect_tables"] = [
        {"table_type": "drs_object", "description": ""},
        {"table_type": "drs_object", "description": ""},
        {"table_type": "not_a_table_type", "description": ""},
    ]
    errors = constants.validate_curated_datasets()
    assert any(
        "data connect table type (not_a_table_type)" in error and "seed table types" in error for error in errors
    )
    assert any("(drs_object) is configured more than once" in error for error in errors)


def test_every_dataset_needs_a_data_connect_table(datasets):
    # the tables mark a dataset as onboarded (curated_dataset_status), so a dataset without one could never be
    datasets[REFGET]["data_connect_tables"] = []
    assert constants.validate_curated_datasets() == [f"dataset ({REFGET}) needs at least one data connect table"]
