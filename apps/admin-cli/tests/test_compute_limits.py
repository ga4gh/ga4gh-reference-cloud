"""Per-user compute platform limits (--max-... options) and their connection's ceilings (D11)"""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from refcloud.config.compute_connections import Connection, ConnectionLimits
from refcloud.handlers.compute_platform import check_limits_within_ceilings, format_limits, parse_limits

CONNECTION = Connection(
    key="local",
    type="nextflow-funnel-docker",
    limits=ConnectionLimits(2, 4, Decimal("7.5"), Decimal("20"), 3600, None),
)


def raw(**values):
    """--max-task-memory-gb 2 arrives from click as {"max_task_memory_gb": "2"}"""
    return {name.replace("-", "_"): value for name, value in values.items()}


def test_values_are_parsed_into_columns():
    limits = parse_limits(raw(max_concurrent_runs="1", max_task_memory_gb="2.5"), allow_none=False)
    assert limits == {"user_max_concurrent_runs": 1, "user_max_task_memory_gb": Decimal("2.5")}


def test_only_given_limits_are_returned():
    assert parse_limits({}, allow_none=False) == {}


def test_none_clears_a_limit_on_update():
    assert parse_limits(raw(max_task_cpu_cores="none"), allow_none=True) == {"user_max_task_cpu_cores": None}
    assert parse_limits(raw(max_task_cpu_cores="NONE"), allow_none=True) == {"user_max_task_cpu_cores": None}


def test_none_is_refused_on_init(capsys):
    with pytest.raises(SystemExit):
        parse_limits(raw(max_task_cpu_cores="none"), allow_none=False)
    assert "--max-task-cpu-cores none only applies to update" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("max_concurrent_runs", "1.5", "--max-concurrent-runs must be a whole number (got 1.5)"),
        ("max_concurrent_runs", "two", "--max-concurrent-runs must be a whole number (got two)"),
        ("max_task_memory_gb", "lots", "--max-task-memory-gb must be a number (got lots)"),
        ("max_task_memory_gb", "0", "--max-task-memory-gb must be greater than zero (got 0)"),
        ("max_run_duration_seconds", "-5", "--max-run-duration-seconds must be greater than zero (got -5)"),
        # not finite: NaN used to crash with a traceback (InvalidOperation) instead of this error, and Infinity was
        # accepted (spec 0016, Task 2)
        ("max_task_memory_gb", "nan", "--max-task-memory-gb must be a number (got nan)"),
        ("max_task_disk_gb", "sNaN", "--max-task-disk-gb must be a number (got sNaN)"),
        ("monthly_core_hours", "Infinity", "--monthly-core-hours must be a number (got Infinity)"),
        ("max_task_memory_gb", "-inf", "--max-task-memory-gb must be a number (got -inf)"),
    ],
)
def test_invalid_values(capsys, option, value, message):
    with pytest.raises(SystemExit) as exit_info:
        parse_limits({option: value}, allow_none=False)
    assert exit_info.value.code == 1
    assert message in capsys.readouterr().out


def test_limits_within_the_ceilings():
    check_limits_within_ceilings(CONNECTION, {"user_max_concurrent_runs": 2, "user_max_task_memory_gb": Decimal("7.5")})


def test_a_limit_above_its_ceiling(capsys):
    with pytest.raises(SystemExit):
        check_limits_within_ceilings(CONNECTION, {"user_max_task_cpu_cores": 5})
    assert "per-user max-task-cpu-cores (5) exceeds connection (local) ceiling (4)" in capsys.readouterr().out


def test_no_ceiling_means_any_limit(capsys):
    # the connection has no monthly core-hours budget
    check_limits_within_ceilings(CONNECTION, {"user_monthly_core_hours": Decimal("1000")})


def test_cleared_limits_are_not_checked():
    check_limits_within_ceilings(CONNECTION, {"user_max_task_cpu_cores": None})


def test_format_limits():
    platform = SimpleNamespace(
        user_max_concurrent_runs=1,
        user_max_task_cpu_cores=None,
        user_max_task_memory_gb=Decimal("2.5"),
        user_max_task_disk_gb=None,
        user_max_run_duration_seconds=None,
        user_monthly_core_hours=None,
    )
    assert format_limits(platform) == "max-concurrent-runs=1, max-task-memory-gb=2.5"
    no_limits = SimpleNamespace(**{name: None for name in vars(platform)})
    assert format_limits(no_limits) == "none (connection ceilings only)"
