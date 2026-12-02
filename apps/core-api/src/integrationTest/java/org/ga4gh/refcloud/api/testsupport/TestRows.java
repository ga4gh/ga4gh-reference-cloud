package org.ga4gh.refcloud.api.testsupport;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import org.springframework.jdbc.core.JdbcTemplate;

// rows for the integration tests, written with SQL as the admin CLI writes them (core-api only reads most of these
// tables), so the tests also check that the entities read what the schema holds
public final class TestRows {

    // a bundled workflow every test platform allowlists (compute/workflows/nextflow/drs-checksum)
    public static final String DRS_CHECKSUM_URL = "refcloud:bundled/drs-checksum";

    private final JdbcTemplate jdbc;

    public TestRows(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    // removes every row the tests write (the truncations cascade to the tables that reference these)
    public void reset() {
        jdbc.execute("TRUNCATE dataset, tag, passport_user, compute_platform, data_connect_table_type,"
                + " data_connect_search CASCADE");
    }

    public void dataset(String id) {
        jdbc.update("INSERT INTO dataset (id, name, description) VALUES (?, ?, ?)", id, "Dataset " + id, "about " + id);
    }

    public void datasetVisa(String visaId, String datasetId) {
        jdbc.update(
                "INSERT INTO passport_visa (id, name, description, dataset_id) VALUES (?, ?, ?, ?)",
                visaId,
                "Visa " + visaId,
                "access to " + datasetId,
                datasetId);
    }

    public void platform(String id, boolean enabled) {
        platform(id, enabled, null, null);
    }

    // a platform on the test connection, with its visa (ga4gh_visa:compute_platform:<id>, as the admin CLI names it)
    // and the bundled drs-checksum workflow allowlisted
    public void platform(String id, boolean enabled, Integer userMaxConcurrentRuns, BigDecimal userMonthlyCoreHours) {
        jdbc.update(
                """
                INSERT INTO compute_platform (id, name, description, connection_key, enabled, user_max_concurrent_runs,
                    user_monthly_core_hours)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                id,
                "Platform " + id,
                "about " + id,
                TestConnections.CONNECTION,
                enabled,
                userMaxConcurrentRuns,
                userMonthlyCoreHours);
        jdbc.update(
                "INSERT INTO passport_visa (id, name, description, compute_platform_id) VALUES (?, ?, ?, ?)",
                platformVisa(id),
                "Visa for " + id,
                "access to " + id,
                id);
        jdbc.update("""
                INSERT INTO compute_platform_workflow (compute_platform_id, workflow_url, name, description,
                    workflow_type, workflow_type_version, source_kind, bundled_path)
                VALUES (?, ?, 'drs-checksum', 'checksums a DRS object', 'NFL', 'DSL2', 'bundled',
                    'compute/workflows/nextflow/drs-checksum')
                """, id, DRS_CHECKSUM_URL);
    }

    public static String platformVisa(String platformId) {
        return "ga4gh_visa:compute_platform:" + platformId;
    }

    // the user's request for the visa, with this status (NotRequested, Requested, Approved, Denied, Revoked, Expired)
    public void access(String userId, String visaId, String status) {
        jdbc.update("INSERT INTO passport_user (id) VALUES (?) ON CONFLICT DO NOTHING", userId);
        jdbc.update("""
                INSERT INTO passport_user_visa_assertion (user_id, visa_id, current_status, current_status_at)
                VALUES (?, ?, CAST(? AS passport_visa_assertion_status), now())
                ON CONFLICT (user_id, visa_id) DO UPDATE SET current_status = EXCLUDED.current_status
                """, userId, visaId, status);
    }

    // a DRS object with one copy in S3, of this size
    public void drsObject(String id, String datasetId, long size) {
        jdbc.update("""
                INSERT INTO drs_object (id, name, size, mime_type, created_time, updated_time, dataset_id)
                VALUES (?, ?, ?, 'application/octet-stream', now(), now(), ?)
                """, id, id, size, datasetId);
        jdbc.update(
                "INSERT INTO aws_s3_access_object (drs_object_id, region, bucket, key) VALUES (?, ?, ?, ?)",
                id,
                "us-east-1",
                "refcloud-integration-test",
                "/" + id);
    }

    // a Data Connect table (of a table type made for it) in the dataset, or platform-wide when datasetId is null
    public void dataConnectTable(String tableName, String datasetId) {
        String type = tableName.replace('.', '_');
        jdbc.update(
                """
                INSERT INTO data_connect_table_type (id, description, data_model_template, internal_query)
                VALUES (?, 'a test table type', CAST(? AS json), 'SELECT id FROM dataset WHERE id = :dataset_id')
                """,
                type,
                "{\"$schema\": \"http://json-schema.org/draft-07/schema#\", \"properties\": {\"id\": {\"type\":"
                        + " \"string\"}}}");
        jdbc.update(
                "INSERT INTO data_connect_table (table_name, dataset_id, table_type) VALUES (?, ?, ?)",
                tableName,
                datasetId,
                type);
    }

    public void run(String id, String platformId, String userId, String state, Instant createdAt) {
        run(id, platformId, userId, state, createdAt, "/runs/" + id);
    }

    // a run whose files are in runDirectory (which the test creates, when anything reads it)
    public void run(String id, String platformId, String userId, String state, Instant createdAt, String runDirectory) {
        jdbc.update(
                """
                INSERT INTO compute_run (id, compute_platform_id, user_id, state, run_directory, workflow_path,
                    max_duration_seconds, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 3600, ?)
                """,
                id,
                platformId,
                userId,
                state,
                runDirectory,
                runDirectory + "/workflow",
                Timestamp.from(createdAt));
    }

    // a task (one CPU core, 1 GB), ended at endedAt (or not ended, when null) having used coreHours
    public void task(
            String id,
            String platformId,
            String userId,
            String runId,
            String state,
            BigDecimal coreHours,
            Instant endedAt,
            Instant createdAt) {
        jdbc.update(
                """
                INSERT INTO compute_task (id, compute_platform_id, user_id, run_id, state, name, cpu_cores, ram_gb,
                    request, created_at, ended_at, core_hours)
                VALUES (?, ?, ?, ?, ?, ?, 1, 1, CAST(? AS jsonb), ?, ?, ?)
                """,
                id,
                platformId,
                userId,
                runId,
                state,
                "task " + id,
                "{\"name\": \"task " + id + "\", \"tags\": {\"purpose\": \"integration\"}}",
                Timestamp.from(createdAt),
                endedAt == null ? null : Timestamp.from(endedAt),
                coreHours);
    }
}
