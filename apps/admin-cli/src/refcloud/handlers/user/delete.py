"""user delete (spec 0016): a researcher's account and everything the refcloud holds for them

The refcloud's rows go first (one transaction), then Hydra's sessions, then the Kratos identity, last so an interrupted
delete can be rerun by email. It stops at the first failure; a rerun is always safe, since what's already gone counts
as done. Run files are deleted by core-api's sweep once their rows are gone (OrphanedRunFilesSweeper); Funnel's records
of the runs' tasks stay (its API has no delete). Personal details only reach the admin's terminal.
"""

from typing import NoReturn

import click

from refcloud.config.database_engine import DatabaseEngine
from refcloud.config.hydra_admin import HydraAdmin, HydraUnavailableError
from refcloud.config.kratos_admin import KratosAdmin, KratosUnavailableError

RERUN = "run the command again to finish: what's already deleted is skipped"


def fail(message) -> NoReturn:
    click.echo(f"error: {message}. exiting")
    raise SystemExit(1)


def user_delete(user_id, email, yes, if_exists):
    database_engine = DatabaseEngine()
    try:
        kratos = KratosAdmin()
        hydra = HydraAdmin()
    except ValueError as error:
        fail(str(error))

    # who: by email only Kratos knows the user ID
    who = f"email ({email})" if email is not None else f"id ({user_id})"
    try:
        if email is not None:
            found = kratos.find_identity_by_email(email)
            user_id, identity = found if found else (None, None)
        else:
            identity = kratos.get_identity(user_id)
    except KratosUnavailableError as error:
        fail(f"could not look up the user in Kratos ({kratos.base_url}: {error}). nothing was deleted")

    rows = database_engine.count_user_rows(user_id) if user_id else {}
    if identity is None and not any(rows.values()):
        if if_exists:
            click.echo(f"done: no user with {who}, nothing to delete")
            return
        hint = " (if their Kratos identity is already gone, delete the rest by user ID: -u)" if email else ""
        fail(f"no user with {who} in Kratos or the refcloud's database{hint}")

    unfinished = database_engine.list_unfinished_runs(user_id)
    if unfinished:
        for run in unfinished:
            click.echo(f"  run {run.id} on {run.compute_platform_id}: {run.state}")
        fail(
            f"user ({user_id}) has {len(unfinished)} run(s) that haven't finished (above). they must end first: "
            "cancelled by the user, or stopped at the platform's maximum run duration"
        )

    if not yes:
        named = f"{user_id}, {identity.email}" if identity else user_id
        click.confirm(
            f"delete user ({named})? this deletes their account, access requests, runs and saved searches, and "
            "can't be undone",
            abort=True,
        )

    deleted = database_engine.delete_user_rows(user_id)
    click.echo(f"deleted from the refcloud's database: {describe(deleted)}")

    try:
        hydra.revoke_sessions(user_id)
    except HydraUnavailableError as error:
        fail(f"could not revoke the user's Hydra sessions ({hydra.base_url}: {error}). {RERUN}")
    click.echo("revoked the user's Hydra sessions")

    try:
        existed = kratos.delete_identity(user_id)
    except KratosUnavailableError as error:
        fail(f"could not delete the user's Kratos identity ({kratos.base_url}: {error}). {RERUN}")
    click.echo("deleted the user's Kratos identity" if existed else "the user's Kratos identity was already gone")

    click.echo(f"done: deleted user ({user_id}). their run files are deleted by core-api within a couple of hours")


def describe(counts):
    """e.g. 3 access requests, 2 runs (5 tasks), 1 saved search"""

    def count(name, singular, plural):
        number = counts.get(name, 0)
        return f"{number} {singular if number == 1 else plural}"

    return (
        f"{count('access_requests', 'access request', 'access requests')}, "
        f"{count('runs', 'run', 'runs')} ({count('tasks', 'task', 'tasks')}), "
        f"{count('saved_searches', 'saved search', 'saved searches')}"
    )
