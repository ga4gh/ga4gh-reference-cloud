"""Smoke tests: the CLI loads, every command group answers --help, and the curated datasets are configured
correctly. None of them touch a database or Kratos"""

import pytest
from click.testing import CliRunner

from refcloud import main
from refcloud.config.constants import CURATED_DATASETS, validate_curated_datasets


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["dataset"],
        ["dataset", "curated"],
        ["seed"],
        ["visa"],
        ["compute-platform"],
        ["compute-platform", "allowlist"],
    ],
)
def test_help(args):
    result = CliRunner().invoke(main, [*args, "--help"])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


def test_curated_datasets_are_valid():
    assert validate_curated_datasets() == []


def test_curated_commands_accept_only_curated_ids():
    result = CliRunner().invoke(main, ["dataset", "curated", "init", "-d", "not-a-curated-dataset"])
    assert result.exit_code == 2
    for dataset_id in CURATED_DATASETS:
        assert dataset_id in result.output
