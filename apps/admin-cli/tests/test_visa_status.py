"""Approving, denying and revoking access requests: which transitions are allowed, and the concurrency check"""

from types import SimpleNamespace

import pytest

from refcloud.handlers.visa import APPROVED, DENIED, REQUESTED, REVOKED
from refcloud.handlers.visa.status import TRANSITIONS, visa_set_request_status

USER = "11111111-2222-4333-8444-555555555555"
VISA = "ga4gh_visa:aws_opendata_registry_1000_genomes"


@pytest.fixture
def visas(fake_database):
    fake_database.install("refcloud.handlers.visa.status")
    fake_database.get_visa_by_id.return_value = object()
    fake_database.update_visa_request_status.return_value = True
    return fake_database


def with_request(engine, status):
    engine.get_visa_request.return_value = SimpleNamespace(current_status=status)


def test_the_transitions():
    # researchers can't re-request after a denial or revocation, so approve is how access is restored
    assert TRANSITIONS == {
        "approve": ([REQUESTED, DENIED, REVOKED], APPROVED),
        "deny": ([REQUESTED], DENIED),
        "revoke": ([APPROVED], REVOKED),
    }


@pytest.mark.parametrize(
    ("action", "status", "to_status"),
    [
        ("approve", REQUESTED, APPROVED),
        ("approve", DENIED, APPROVED),
        ("approve", REVOKED, APPROVED),
        ("deny", REQUESTED, DENIED),
        ("revoke", APPROVED, REVOKED),
    ],
)
def test_allowed(visas, capsys, action, status, to_status):
    with_request(visas, status)

    visa_set_request_status(action, USER, VISA)

    from_statuses, _ = TRANSITIONS[action]
    visas.update_visa_request_status.assert_called_once_with(USER, VISA, from_statuses, to_status)
    assert f"is now {to_status} (was {status})" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("action", "status"),
    [
        ("approve", APPROVED),
        ("deny", APPROVED),
        ("deny", DENIED),
        ("deny", REVOKED),
        ("revoke", REQUESTED),
        ("revoke", DENIED),
        ("revoke", REVOKED),
    ],
)
def test_refused(visas, capsys, action, status):
    with_request(visas, status)

    with pytest.raises(SystemExit) as exit_info:
        visa_set_request_status(action, USER, VISA)

    assert exit_info.value.code == 1
    assert f"cannot {action} the request" in capsys.readouterr().out
    visas.update_visa_request_status.assert_not_called()


def test_unknown_visa(visas, capsys):
    visas.get_visa_by_id.return_value = None
    with pytest.raises(SystemExit):
        visa_set_request_status("approve", USER, VISA)
    assert f"visa with id ({VISA}) does not exist" in capsys.readouterr().out


def test_no_request(visas, capsys):
    visas.get_visa_request.return_value = None
    with pytest.raises(SystemExit):
        visa_set_request_status("approve", USER, VISA)
    assert f"user ({USER}) has not requested access" in capsys.readouterr().out


def test_a_concurrent_change_is_reported(visas, capsys):
    # the update re-checks the status in the same statement; another admin got there first
    with_request(visas, REQUESTED)
    visas.update_visa_request_status.return_value = False

    with pytest.raises(SystemExit) as exit_info:
        visa_set_request_status("approve", USER, VISA)

    assert exit_info.value.code == 1
    assert "changed while updating. retry" in capsys.readouterr().out
