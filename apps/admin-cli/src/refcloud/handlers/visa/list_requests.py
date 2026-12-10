import datetime

import click

from refcloud.config.database_engine import DatabaseEngine
from refcloud.config.kratos_admin import KratosAdmin, KratosUnavailableError
from refcloud.handlers.visa import echo_table

UNKNOWN = "unknown"


def visa_list_requests(status, visa_id):
    database_engine = DatabaseEngine()

    if visa_id is not None and database_engine.get_visa_by_id(visa_id) is None:
        click.echo(f"error: visa with id ({visa_id}) does not exist in the database. exiting")
        raise SystemExit(1)

    # "all" lists every status
    requests = database_engine.list_visa_requests(status=None if status == "all" else status, visa_id=visa_id)

    if not requests:
        click.echo(f"no access requests found (status: {status}{f', visa: {visa_id}' if visa_id else ''})")
        return

    identities, warnings = lookup_identities({request.user_id for request in requests})

    rows = []
    for request in requests:
        identity = identities.get(request.user_id)
        rows.append(
            [
                request.user_id,
                identity.email if identity else UNKNOWN,
                identity.first_name if identity else "",
                identity.last_name if identity else "",
                request.visa_id,
                request.visa_name,
                request.current_status,
                format_utc(request.current_status_at),
            ]
        )
    echo_table(["USER ID", "EMAIL", "FIRST NAME", "LAST NAME", "VISA ID", "VISA NAME", "STATUS", "STATUS SINCE"], rows)
    for warning in warnings:
        click.echo(warning)


def lookup_identities(user_ids):
    """Each user's Kratos identity, by user ID (the user ID is the Kratos identity ID), and warnings to show after
    the table. Users Kratos can't tell us about are left out, and shown as unknown: the list still works without
    Kratos"""
    try:
        kratos = KratosAdmin()
    except ValueError as e:
        return {}, [f"warning: {e}. users are shown as {UNKNOWN}"]

    identities = {}
    not_found = 0
    warnings = []
    for user_id in sorted(user_ids):
        try:
            identity = kratos.get_identity(user_id)
        except KratosUnavailableError as e:
            # one warning, and no more calls: each would wait for the same timeout
            warnings.append(
                f"warning: could not look up users in Kratos ({kratos.base_url}: {e}). "
                f"users without details are shown as {UNKNOWN}"
            )
            break
        if identity is None:
            not_found += 1
        else:
            identities[user_id] = identity

    if not_found:
        warnings.insert(
            0,
            f"warning: {not_found} user(s) have no Kratos identity (the account may have been deleted). "
            f"they are shown as {UNKNOWN}",
        )
    return identities, warnings


def format_utc(timestamp):
    """Format a timestamp (timezone-aware) in UTC, e.g. 2026-11-11 20:24:16 UTC"""
    if timestamp is None:
        return ""
    return timestamp.astimezone(datetime.UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
