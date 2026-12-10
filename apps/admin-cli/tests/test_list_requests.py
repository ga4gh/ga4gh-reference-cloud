"""visa list-requests: the table, and the requesters' details from Kratos, which must never stop the list.
Every identity here is made up"""

import datetime
from types import SimpleNamespace

import pytest

from refcloud.config.kratos_admin import Identity, KratosUnavailableError
from refcloud.handlers.visa import list_requests
from refcloud.handlers.visa.list_requests import lookup_identities, visa_list_requests

VISA = "ga4gh_visa:aws_opendata_registry_1000_genomes"
ADA, NONAME, GONE = "aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002", "zz-gone"


class FakeKratos:
    """Stands in for KratosAdmin: known identities, others 404 (None). unavailable_after: fail from that call on"""

    base_url = "http://kratos.test:4434"

    def __init__(self, identities, unavailable_after=None):
        self.identities = identities
        self.unavailable_after = unavailable_after
        self.calls = []

    def get_identity(self, identity_id):
        self.calls.append(identity_id)
        if self.unavailable_after is not None and len(self.calls) > self.unavailable_after:
            raise KratosUnavailableError("timed out")
        return self.identities.get(identity_id)


@pytest.fixture
def kratos(monkeypatch):
    fake = FakeKratos(
        {
            ADA: Identity(email="ada.example@example.org", first_name="Ada", last_name="Example"),
            NONAME: Identity(email="no.name@example.org", first_name="", last_name=""),
        }
    )
    monkeypatch.setattr(list_requests, "KratosAdmin", lambda: fake)
    return fake


def request(user_id, status="Requested"):
    return SimpleNamespace(
        user_id=user_id,
        visa_id=VISA,
        visa_name="GA4GH Visa: 1000 Genomes",
        current_status=status,
        current_status_at=datetime.datetime(2026, 11, 30, 18, 21, 17, tzinfo=datetime.UTC),
    )


@pytest.fixture
def requests(fake_database):
    fake_database.install("refcloud.handlers.visa.list_requests")
    fake_database.get_visa_by_id.return_value = object()
    fake_database.list_visa_requests.return_value = [request(ADA), request(NONAME), request(ADA, "Approved")]
    return fake_database


def test_found_identities(kratos):
    identities, warnings = lookup_identities({ADA, NONAME})
    assert identities[ADA].first_name == "Ada"
    assert identities[NONAME].email == "no.name@example.org"
    assert warnings == []


def test_each_user_is_looked_up_once(kratos, requests):
    visa_list_requests("all", None)
    assert sorted(kratos.calls) == sorted([ADA, NONAME])


def test_an_identity_that_is_gone(kratos):
    identities, warnings = lookup_identities({ADA, GONE})
    assert GONE not in identities
    assert warnings == [
        "warning: 1 user(s) have no Kratos identity (the account may have been deleted). they are shown as unknown"
    ]


def test_kratos_unavailable_stops_the_lookups(kratos):
    kratos.unavailable_after = 1  # the second call fails
    identities, warnings = lookup_identities({ADA, NONAME, GONE})

    # users are looked up in order (ADA, NONAME, GONE): ADA is found, NONAME fails, and GONE is never asked about,
    # since each call would wait for the same timeout
    assert kratos.calls == [ADA, NONAME]
    assert list(identities) == [ADA]
    assert len(warnings) == 1
    assert warnings[0].startswith("warning: could not look up users in Kratos (http://kratos.test:4434: timed out)")


def test_an_invalid_kratos_url(monkeypatch):
    def invalid():
        raise ValueError("KRATOS_ADMIN_URL must be an http or https URL, not (file:///etc/passwd)")

    monkeypatch.setattr(list_requests, "KratosAdmin", invalid)
    identities, warnings = lookup_identities({ADA})
    assert identities == {}
    assert warnings == [
        "warning: KRATOS_ADMIN_URL must be an http or https URL, not (file:///etc/passwd). users are shown as unknown",
    ]


def test_the_table(kratos, requests, capsys):
    visa_list_requests("all", None)

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == "USER ID EMAIL FIRST NAME LAST NAME VISA ID VISA NAME STATUS STATUS SINCE".split()
    assert lines[2].split()[:4] == [ADA, "ada.example@example.org", "Ada", "Example"]
    # a missing name is left blank: the email is followed straight by the visa
    assert lines[3].split()[:3] == [NONAME, "no.name@example.org", VISA]
    assert lines[2].rstrip().endswith("2026-11-30 18:21:17 UTC")
    assert len(lines) == 5  # header, rule, three requests, no warnings


def test_unknown_users_in_the_table(kratos, requests, capsys):
    requests.list_visa_requests.return_value = [request(GONE)]
    visa_list_requests("Requested", None)

    lines = capsys.readouterr().out.splitlines()
    assert lines[2].split()[:3] == [GONE, "unknown", VISA]
    assert lines[-1].startswith("warning: 1 user(s) have no Kratos identity")


def test_the_status_filter_is_passed_on(kratos, requests):
    visa_list_requests("all", None)
    requests.list_visa_requests.assert_called_with(status=None, visa_id=None)
    visa_list_requests("Denied", VISA)
    requests.list_visa_requests.assert_called_with(status="Denied", visa_id=VISA)


def test_no_requests_means_no_kratos_calls(kratos, requests, capsys):
    requests.list_visa_requests.return_value = []
    visa_list_requests("Denied", None)
    assert kratos.calls == []
    assert capsys.readouterr().out == "no access requests found (status: Denied)\n"


def test_an_unknown_visa(kratos, requests, capsys):
    requests.get_visa_by_id.return_value = None
    with pytest.raises(SystemExit) as exit_info:
        visa_list_requests("all", "ga4gh_visa:nope")
    assert exit_info.value.code == 1
    assert "visa with id (ga4gh_visa:nope) does not exist" in capsys.readouterr().out
