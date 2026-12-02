"""user delete: who it finds, what it refuses, the order it deletes in, and failures partway (spec 0016). Kratos,
Hydra and the database are stand-ins; every identity is made up"""

from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from refcloud import main
from refcloud.config.hydra_admin import HydraUnavailableError
from refcloud.config.kratos_admin import Identity, KratosUnavailableError
from refcloud.handlers.user import delete as user_delete_module
from refcloud.handlers.user.delete import describe

USER = "aaaaaaaa-0000-4000-8000-000000000001"
EMAIL = "test.researcher@example.org"
ROWS = {"access_requests": 2, "tasks": 3, "runs": 1, "saved_searches": 0, "passport_user": 1}
NO_ROWS = dict.fromkeys(ROWS, 0)


class FakeKratos:
    base_url = "http://kratos.test:4434"

    def __init__(self, steps):
        self.steps = steps  # the calls, in order, shared with the other stand-ins
        self.identities = {USER: Identity(EMAIL, "Test", "Researcher")}
        self.fail_on = None

    def _maybe_fail(self, call):
        if self.fail_on == call:
            raise KratosUnavailableError("timed out")

    def find_identity_by_email(self, email):
        self._maybe_fail("find")
        return next(((i, identity) for i, identity in self.identities.items() if identity.email == email), None)

    def get_identity(self, identity_id):
        self._maybe_fail("get")
        return self.identities.get(identity_id)

    def delete_identity(self, identity_id):
        self._maybe_fail("delete")
        self.steps.append("kratos: delete identity")
        return self.identities.pop(identity_id, None) is not None


class FakeHydra:
    base_url = "http://hydra.test:4445"

    def __init__(self, steps):
        self.steps = steps
        self.fail = False

    def revoke_sessions(self, subject):
        if self.fail:
            raise HydraUnavailableError("HTTP 503")
        self.steps.append(f"hydra: revoke {subject}")


@pytest.fixture
def stack(fake_database, monkeypatch):
    steps = []
    kratos, hydra = FakeKratos(steps), FakeHydra(steps)
    monkeypatch.setattr(user_delete_module, "KratosAdmin", lambda: kratos)
    monkeypatch.setattr(user_delete_module, "HydraAdmin", lambda: hydra)
    fake_database.install("refcloud.handlers.user.delete")
    fake_database.count_user_rows.return_value = dict(ROWS)
    fake_database.list_unfinished_runs.return_value = []

    def delete_rows(user_id):
        steps.append(f"database: delete rows of {user_id}")
        return dict(ROWS)

    fake_database.delete_user_rows.side_effect = delete_rows
    return SimpleNamespace(steps=steps, kratos=kratos, hydra=hydra, database=fake_database)


def run(*args, answer=None):
    return CliRunner().invoke(main, ["user", "delete", *args], input=answer)


def test_by_email(stack):
    result = run("--email", EMAIL, "-y")

    assert result.exit_code == 0, result.output
    # the rows first, the identity last, so an interrupted delete can be rerun by email
    assert stack.steps == [f"database: delete rows of {USER}", f"hydra: revoke {USER}", "kratos: delete identity"]
    assert "deleted from the refcloud's database: 2 access requests, 1 run (3 tasks), 0 saved searches" in result.output
    assert "revoked the user's Hydra sessions" in result.output
    assert "deleted the user's Kratos identity" in result.output
    assert f"done: deleted user ({USER})" in result.output


def test_by_user_id(stack):
    result = run("-u", USER, "-y")
    assert result.exit_code == 0, result.output
    assert stack.steps[-1] == "kratos: delete identity"


def test_it_asks_first(stack):
    result = run("-u", USER, answer="n\n")
    assert result.exit_code == 1  # click's abort
    assert f"delete user ({USER}, {EMAIL})?" in result.output
    assert stack.steps == []


def test_confirming(stack):
    result = run("-u", USER, answer="y\n")
    assert result.exit_code == 0, result.output
    assert len(stack.steps) == 3


@pytest.mark.parametrize("args", [["-u", "nobody"], ["--email", "nobody@example.org"]])
def test_no_such_user_is_an_error(stack, args):
    stack.database.count_user_rows.return_value = dict(NO_ROWS)
    result = run(*args, "-y")
    assert result.exit_code == 1
    assert "error: no user with" in result.output
    assert stack.steps == []


def test_no_such_user_with_if_exists(stack):
    result = run("--email", "nobody@example.org", "-y", "--if-exists")
    assert result.exit_code == 0, result.output
    assert result.output == "done: no user with email (nobody@example.org), nothing to delete\n"
    assert stack.steps == []


def test_an_unknown_email_hints_at_the_user_id(stack):
    result = run("--email", "nobody@example.org", "-y")
    assert "(if their Kratos identity is already gone, delete the rest by user ID: -u)" in result.output


def test_rows_left_after_the_identity_is_gone(stack):
    # e.g. an identity deleted outside the CLI: the rest goes by user ID
    stack.kratos.identities.clear()
    result = run("-u", USER, "-y")
    assert result.exit_code == 0, result.output
    assert "the user's Kratos identity was already gone" in result.output


def test_unfinished_runs_are_refused(stack):
    stack.database.list_unfinished_runs.return_value = [
        SimpleNamespace(id="r1", compute_platform_id="nextflow-demo", state="RUNNING"),
    ]
    result = run("-u", USER, "-y")
    assert result.exit_code == 1
    assert "run r1 on nextflow-demo: RUNNING" in result.output
    assert "has 1 run(s) that haven't finished" in result.output
    assert stack.steps == []


def test_kratos_unreachable_before_anything_is_deleted(stack):
    stack.kratos.fail_on = "find"
    result = run("--email", EMAIL, "-y")
    assert result.exit_code == 1
    assert (
        "could not look up the user in Kratos (http://kratos.test:4434: timed out). nothing was deleted"
        in result.output
    )
    assert stack.steps == []


def test_hydra_failing_stops_before_the_identity(stack):
    stack.hydra.fail = True
    result = run("--email", EMAIL, "-y")
    assert result.exit_code == 1
    assert stack.steps == [f"database: delete rows of {USER}"]
    assert "could not revoke the user's Hydra sessions (http://hydra.test:4445: HTTP 503)" in result.output
    assert "run the command again to finish" in result.output


def test_a_rerun_finishes_the_job(stack):
    stack.hydra.fail = True
    run("--email", EMAIL, "-y")
    # the rows are gone, the identity isn't: by email it's still found, and finished
    stack.hydra.fail = False
    stack.database.count_user_rows.return_value = dict(NO_ROWS)
    result = run("--email", EMAIL, "-y")
    assert result.exit_code == 0, result.output
    assert stack.steps[-1] == "kratos: delete identity"


def test_kratos_failing_to_delete(stack):
    stack.kratos.fail_on = "delete"
    result = run("-u", USER, "-y")
    assert result.exit_code == 1
    assert "could not delete the user's Kratos identity" in result.output


@pytest.mark.parametrize("args", [[], ["-u", USER, "--email", EMAIL]])
def test_exactly_one_of_user_id_and_email(stack, args):
    result = run(*args)
    assert result.exit_code == 2
    assert "give either --user-id (-u) or --email" in result.output


def test_an_invalid_admin_url(stack, monkeypatch):
    def invalid():
        raise ValueError("HYDRA_ADMIN_URL must be an http or https URL, not (ftp://hydra)")

    monkeypatch.setattr(user_delete_module, "HydraAdmin", invalid)
    result = run("-u", USER, "-y")
    assert result.exit_code == 1
    assert "HYDRA_ADMIN_URL must be an http or https URL" in result.output


def test_describe():
    assert describe({"access_requests": 1, "runs": 2, "tasks": 1, "saved_searches": 1}) == (
        "1 access request, 2 runs (1 task), 1 saved search"
    )
    assert describe({}) == "0 access requests, 0 runs (0 tasks), 0 saved searches"
