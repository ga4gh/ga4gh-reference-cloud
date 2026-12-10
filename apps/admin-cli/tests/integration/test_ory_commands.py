"""The commands that call Ory's admin APIs, against Kratos and Hydra in containers: visa list-requests (names from
Kratos) and user delete (rows, Hydra sessions, then the Kratos identity). Every identity is made up"""

from sqlalchemy import text

PLATFORM_VISA = "ga4gh_visa:compute_platform:p1"


def platform_with_requests(db, *user_ids, status="Requested"):
    """A compute platform, and an access request from each user"""
    db.execute(
        text("INSERT INTO compute_platform (id, name, description, connection_key) VALUES ('p1', 'P1', 'd', 'c')")
    )
    db.execute(
        text("INSERT INTO passport_visa (id, name, description, compute_platform_id) VALUES (:v, 'V', 'v', 'p1')"),
        {"v": PLATFORM_VISA},
    )
    for user_id in user_ids:
        db.execute(text("INSERT INTO passport_user (id) VALUES (:u)"), {"u": user_id})
        db.execute(
            text(
                "INSERT INTO passport_user_visa_assertion (user_id, visa_id, current_status, current_status_at)"
                " VALUES (:u, :v, CAST(:s AS passport_visa_assertion_status), now())"
            ),
            {"u": user_id, "v": PLATFORM_VISA, "s": status},
        )
    db.commit()


def add_run(db, run_id, user_id, state):
    db.execute(
        text(
            "INSERT INTO compute_run (id, compute_platform_id, user_id, state, run_directory, workflow_path,"
            " max_duration_seconds) VALUES (:id, 'p1', :u, :s, :d, :d, 3600)"
        ),
        {"id": run_id, "u": user_id, "s": state, "d": f"/runs/{run_id}"},
    )
    db.execute(
        text(
            "INSERT INTO compute_task (id, compute_platform_id, user_id, run_id, state, cpu_cores, ram_gb, request)"
            " VALUES (:id, 'p1', :u, :r, 'COMPLETE', 1, 1, '{}')"
        ),
        {"id": f"{run_id}-task", "u": user_id, "r": run_id},
    )
    db.commit()


def count(db, table, user_column, user_id):
    db.rollback()  # a fresh snapshot
    return db.execute(
        text(f"SELECT count(*) FROM {table} WHERE {user_column} = :u"),  # noqa: S608 - fixed names
        {"u": user_id},
    ).scalar()


def test_list_requests_names_each_requester_from_kratos(refcloud, db, kratos):
    known = kratos.create_identity("ada.lovelace@example.org", "Ada", "Lovelace")
    # a user whose identity is gone (deleted in Kratos alone)
    gone = "dddddddd-0000-4000-8000-000000000009"
    platform_with_requests(db, known, gone)

    result = refcloud("visa", "list-requests")
    assert result.exit_code == 0, result.output
    rows = {
        line.split()[0]: line
        for line in result.output.splitlines()
        if line.split() and line.split()[0] in (known, gone)
    }
    assert "ada.lovelace@example.org" in rows[known]
    assert "Ada" in rows[known]
    assert "Lovelace" in rows[known]
    assert "unknown" in rows[gone]


def test_user_delete_removes_the_users_rows_sessions_and_identity(refcloud, db, kratos):
    researcher = kratos.create_identity("grace.hopper@example.org", "Grace", "Hopper")
    other = kratos.create_identity("katherine.johnson@example.org", "Katherine", "Johnson")
    platform_with_requests(db, researcher, other, status="Approved")
    add_run(db, "run-1", researcher, "COMPLETE")
    add_run(db, "run-2", other, "COMPLETE")
    db.execute(
        text(
            "INSERT INTO data_connect_search (id, user_id, data_model, table_names, size_bytes, expires_at)"
            " VALUES (gen_random_uuid(), :u, '{}', '{}', 0, now() + interval '1 hour')"
        ),
        {"u": researcher},
    )
    db.commit()

    # by email, in any case (Kratos's identifier lookup ignores it)
    result = refcloud("user", "delete", "--email", "Grace.Hopper@example.org", "-y")
    assert result.exit_code == 0, result.output
    for table in ("passport_user_visa_assertion", "compute_run", "compute_task", "data_connect_search"):
        assert count(db, table, "user_id", researcher) == 0, table
    assert count(db, "passport_user", "id", researcher) == 0
    assert not kratos.identity_exists(researcher)

    # nobody else's
    assert count(db, "compute_run", "user_id", other) == 1
    assert count(db, "passport_user_visa_assertion", "user_id", other) == 1
    assert kratos.identity_exists(other)

    # again: no such user, which --if-exists accepts
    assert refcloud("user", "delete", "--email", "grace.hopper@example.org", "-y").exit_code == 1
    result = refcloud("user", "delete", "--email", "grace.hopper@example.org", "-y", "--if-exists")
    assert result.exit_code == 0, result.output
    assert "nothing to delete" in result.output


def test_user_delete_refuses_a_user_with_an_unfinished_run(refcloud, db, kratos):
    researcher = kratos.create_identity("mary.jackson@example.org", "Mary", "Jackson")
    platform_with_requests(db, researcher, status="Approved")
    add_run(db, "run-active", researcher, "RUNNING")

    result = refcloud("user", "delete", "-u", researcher, "-y")
    assert result.exit_code == 1
    assert "run-active" in result.output
    # nothing deleted
    assert count(db, "compute_run", "user_id", researcher) == 1
    assert count(db, "passport_user", "id", researcher) == 1
    assert kratos.identity_exists(researcher)
