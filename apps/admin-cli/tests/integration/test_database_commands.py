"""The database commands against Postgres migrated with core-api's changelog: what each writes, what it refuses, and
that the schema's constraints and cascades agree with what the CLI expects. Onboarding's S3 listing is stubbed"""

import datetime

from sqlalchemy import text

from refcloud.config.constants import CURATED_DATASETS

GENOMES = "aws_opendata_registry_1000_genomes"
GENOMES_VISA = f"ga4gh_visa:{GENOMES}"
USER = "aaaaaaaa-0000-4000-8000-000000000001"


def scalar(db, sql, **params):
    return db.execute(text(sql), params).scalar()


def one_object(_s3_client):
    """Stands in for the 1000 Genomes onboarder: one object, as it yields them"""
    now = datetime.datetime.now(datetime.UTC)
    yield {
        "file_keys": ["k1"],
        "file_objs": {
            "k1": {
                "drs_object": {
                    "id": "HG00096.integration.bam",
                    "name": "HG00096.integration.bam",
                    "description": "an integration test object",
                    "size": 1000,
                    "mime_type": "application/octet-stream",
                    "created_time": now,
                    "updated_time": now,
                    "version": "1",
                },
                "aliases": ["HG00096 integration test file"],
                "checksums": [{"checksum": "0123456789abcdef0123456789abcdef", "type": "etag"}],
                "aws_s3_access_objects": [
                    {"region": "us-east-1", "bucket": "refcloud-integration-test", "key": "/HG00096.integration.bam"}
                ],
            }
        },
    }


def test_a_curated_dataset_is_seeded_initialized_onboarded_reset_and_deleted(refcloud, db, monkeypatch):
    monkeypatch.setitem(CURATED_DATASETS[GENOMES]["data_source"]["s3info"], "custom_onboarding_function", one_object)

    # init needs seed's table types first
    result = refcloud("dataset", "curated", "init", "-d", GENOMES)
    assert result.exit_code == 1, result.output

    result = refcloud("seed")
    assert result.exit_code == 0, result.output
    assert scalar(db, "SELECT count(*) FROM data_connect_table_type") > 0

    result = refcloud("dataset", "curated", "init", "-d", GENOMES)
    assert result.exit_code == 0, result.output
    assert scalar(db, "SELECT dataset_id FROM passport_visa WHERE id = :v", v=GENOMES_VISA) == GENOMES
    assert scalar(db, "SELECT count(*) FROM dataset_tag WHERE dataset_id = :d", d=GENOMES) > 0
    assert refcloud("dataset", "curated", "init", "-d", GENOMES).exit_code == 1

    result = refcloud("dataset", "curated", "onboard", "-d", GENOMES)
    assert result.exit_code == 0, result.output
    assert scalar(db, "SELECT dataset_id FROM drs_object WHERE id = 'HG00096.integration.bam'") == GENOMES
    assert scalar(db, "SELECT type::text FROM drs_object_checksum") == "etag"
    assert scalar(db, "SELECT bucket FROM aws_s3_access_object") == "refcloud-integration-test"
    tables = len(CURATED_DATASETS[GENOMES]["data_connect_tables"])
    assert scalar(db, "SELECT count(*) FROM data_connect_table WHERE dataset_id = :d", d=GENOMES) == tables
    assert "onboarded" in refcloud("dataset", "curated", "list").output.lower()

    # onboarding isn't idempotent, so an onboarded dataset is refused
    result = refcloud("dataset", "curated", "onboard", "-d", GENOMES)
    assert result.exit_code == 1
    assert "already onboarded (1 drs objects)" in result.output

    # reset keeps the dataset, its visa and researchers' access; delete removes them
    db.execute(text("INSERT INTO passport_user (id) VALUES (:u)"), {"u": USER})
    db.execute(
        text(
            "INSERT INTO passport_user_visa_assertion (user_id, visa_id, current_status, current_status_at)"
            " VALUES (:u, :v, 'Approved', now())"
        ),
        {"u": USER, "v": GENOMES_VISA},
    )
    db.commit()
    result = refcloud("dataset", "reset", "-d", GENOMES, "-y")
    assert result.exit_code == 0, result.output
    assert scalar(db, "SELECT count(*) FROM drs_object") == 0
    assert scalar(db, "SELECT count(*) FROM data_connect_table WHERE dataset_id = :d", d=GENOMES) == 0
    assert scalar(db, "SELECT count(*) FROM passport_user_visa_assertion") == 1
    assert refcloud("dataset", "curated", "onboard", "-d", GENOMES).exit_code == 0

    result = refcloud("dataset", "delete", "-d", GENOMES)
    assert result.exit_code == 0, result.output
    assert scalar(db, "SELECT count(*) FROM dataset") == 0
    assert scalar(db, "SELECT count(*) FROM passport_visa") == 0
    assert scalar(db, "SELECT count(*) FROM passport_user_visa_assertion") == 0


def test_a_compute_platform_is_created_disabled_with_its_visa_and_deleted_with_everything(refcloud, db):
    assert refcloud("compute-platform", "init", "-p", "p1", "--name", "P1", "--description", "d", "--connection",
                    "nowhere").exit_code == 1  # fmt: skip
    # per-user limits can't exceed the connection's (4 runs at a time)
    result = refcloud(
        "compute-platform", "init", "-p", "p1", "--name", "P1", "--description", "d",
        "--connection", "integration-test", "--max-concurrent-runs", "5",
    )  # fmt: skip
    assert result.exit_code == 1, result.output

    result = refcloud(
        "compute-platform", "init", "-p", "p1", "--name", "P1", "--description", "d",
        "--connection", "integration-test", "--max-concurrent-runs", "2",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    platform = db.execute(text("SELECT enabled, user_max_concurrent_runs FROM compute_platform WHERE id = 'p1'")).one()
    assert (platform.enabled, platform.user_max_concurrent_runs) == (False, 2)
    visa = "ga4gh_visa:compute_platform:p1"
    assert scalar(db, "SELECT compute_platform_id FROM passport_visa WHERE id = :v", v=visa) == "p1"

    result = refcloud(
        "compute-platform", "allowlist", "add", "-p", "p1", "--name", "drs-checksum", "--description", "checksums",
        "--bundled", "drs-checksum",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "refcloud:bundled/drs-checksum" in refcloud("compute-platform", "allowlist", "list", "-p", "p1").output
    assert refcloud("compute-platform", "allowlist", "add", "-p", "p1", "--name", "x", "--description", "x",
                    "--bundled", "no-such-workflow").exit_code == 1  # fmt: skip

    assert refcloud("compute-platform", "enable", "-p", "p1").exit_code == 0
    assert scalar(db, "SELECT enabled FROM compute_platform WHERE id = 'p1'") is True
    result = refcloud("compute-platform", "update", "-p", "p1", "--name", "P1 renamed")
    assert result.exit_code == 0, result.output
    assert "P1 renamed" in scalar(db, "SELECT name FROM passport_visa WHERE id = :v", v=visa)

    # an access request, to see the delete cascade to it
    db.execute(text("INSERT INTO passport_user (id) VALUES (:u)"), {"u": USER})
    db.execute(
        text(
            "INSERT INTO passport_user_visa_assertion (user_id, visa_id, current_status, current_status_at)"
            " VALUES (:u, :v, 'Requested', now())"
        ),
        {"u": USER, "v": visa},
    )
    db.commit()
    result = refcloud("compute-platform", "delete", "-p", "p1", "-y")
    assert result.exit_code == 0, result.output
    for table in ("compute_platform", "passport_visa", "compute_platform_workflow", "passport_user_visa_assertion"):
        assert scalar(db, f"SELECT count(*) FROM {table}") == 0, table  # noqa: S608 - fixed table names


def test_access_requests_change_status_only_by_the_allowed_transitions(refcloud, db):
    db.execute(text("INSERT INTO dataset (id, name, description) VALUES ('d1', 'D1', 'd')"))
    db.execute(
        text("INSERT INTO passport_visa (id, name, description, dataset_id) VALUES ('ga4gh_visa:d1', 'V', 'v', 'd1')")
    )
    db.execute(text("INSERT INTO passport_user (id) VALUES (:u)"), {"u": USER})
    db.execute(
        text(
            "INSERT INTO passport_user_visa_assertion (user_id, visa_id, current_status, current_status_at)"
            " VALUES (:u, 'ga4gh_visa:d1', 'Requested', now())"
        ),
        {"u": USER},
    )
    db.commit()

    def status():
        db.rollback()  # a fresh snapshot
        return scalar(db, "SELECT current_status::text FROM passport_user_visa_assertion WHERE user_id = :u", u=USER)

    def visa(action):
        return refcloud("visa", action, "-u", USER, "-v", "ga4gh_visa:d1")

    assert visa("revoke").exit_code == 1  # only an approved request is revoked
    assert visa("approve").exit_code == 0
    assert status() == "Approved"
    assert visa("deny").exit_code == 1  # only a requested one is denied
    assert visa("revoke").exit_code == 0
    assert status() == "Revoked"
    assert visa("approve").exit_code == 0
    assert status() == "Approved"

    listed = refcloud("visa", "list").output
    assert "ga4gh_visa:d1" in listed
    assert refcloud("visa", "approve", "-u", "nobody", "-v", "ga4gh_visa:d1").exit_code == 1
