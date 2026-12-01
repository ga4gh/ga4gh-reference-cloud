package org.ga4gh.refcloud.api.testsupport;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.Network;
import org.testcontainers.containers.output.ToStringConsumer;
import org.testcontainers.containers.startupcheck.OneShotStartupCheckStrategy;
import org.testcontainers.images.builder.Transferable;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.utility.MountableFile;

// a throwaway Postgres for the integration tests, with the production schema: the changelog applied by the Liquibase
// image the migration image is built from (liquibase/Dockerfile), as the deployments' migration Job does. one per test
// JVM, shared by every test class (each resets the rows it uses); Testcontainers removes it when the JVM exits
public final class TestDatabase {

    // postgres:18.6-alpine
    private static final DockerImageName POSTGRES_IMAGE = DockerImageName.parse(
                    "postgres@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b")
            .asCompatibleSubstituteFor("postgres");

    // liquibase/liquibase:4.33.0: keep the version in sync with liquibase/Dockerfile
    private static final DockerImageName LIQUIBASE_IMAGE = DockerImageName.parse(
            "liquibase/liquibase@sha256:e116c935ba22b59a22165207f65c268e363269de30bb1fedacff3755c2abaa8c");

    public static final String DATABASE = "refcloudapi";

    public static final String USERNAME = "refcloudapi";

    public static final String PASSWORD = "integration";

    // Data Connect's restricted role, which the changelog grants to (scripts/lib/common.sh creates it locally, the
    // setup Job in helm); created before the changelog runs
    public static final String READER_USERNAME = "data_connect_reader";

    public static final String READER_PASSWORD = "integration-reader";

    private static final String NETWORK_ALIAS = "postgres";

    private static final String CREATE_READER_ROLE = """
            CREATE ROLE data_connect_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '%s';
            ALTER ROLE data_connect_reader SET default_transaction_read_only = on;
            ALTER ROLE data_connect_reader SET statement_timeout = '30s';
            """.formatted(READER_PASSWORD);

    private static PostgreSQLContainer postgres;

    private TestDatabase() {}

    // starts the database and applies the changelog, once
    public static synchronized PostgreSQLContainer start() {
        if (postgres != null) {
            return postgres;
        }
        Network network = Network.newNetwork();
        PostgreSQLContainer container = new PostgreSQLContainer(POSTGRES_IMAGE)
                .withDatabaseName(DATABASE)
                .withUsername(USERNAME)
                .withPassword(PASSWORD)
                .withNetwork(network)
                .withNetworkAliases(NETWORK_ALIAS)
                // run by the image's entrypoint before the database accepts connections
                .withCopyToContainer(
                        Transferable.of(CREATE_READER_ROLE), "/docker-entrypoint-initdb.d/00-data-connect-reader.sql");
        container.start();
        migrate(network);
        postgres = container;
        return postgres;
    }

    private static void migrate(Network network) {
        ToStringConsumer output = new ToStringConsumer();
        try (GenericContainer<?> liquibase = new GenericContainer<>(LIQUIBASE_IMAGE)
                .withNetwork(network)
                .withCopyFileToContainer(MountableFile.forHostPath(changelog()), "/liquibase/dbchangelog.xml")
                .withEnv("LIQUIBASE_COMMAND_URL", "jdbc:postgresql://" + NETWORK_ALIAS + ":5432/" + DATABASE)
                .withEnv("LIQUIBASE_COMMAND_USERNAME", USERNAME)
                .withEnv("LIQUIBASE_COMMAND_PASSWORD", PASSWORD)
                // the migration image's command (liquibase/Dockerfile)
                .withCommand("liquibase", "--changeLogFile=dbchangelog.xml", "update")
                .withLogConsumer(output)
                .withStartupCheckStrategy(new OneShotStartupCheckStrategy().withTimeout(Duration.ofMinutes(5)))) {
            liquibase.start();
        } catch (RuntimeException exception) {
            throw new IllegalStateException("the changelog didn't apply:\n" + output.toUtf8String(), exception);
        }
    }

    // liquibase/dbchangelog.xml, whose path build.gradle passes in
    private static Path changelog() {
        String path = System.getProperty("refcloud.integration-test.changelog");
        if (path == null || !Files.isRegularFile(Path.of(path))) {
            throw new IllegalStateException(
                    "refcloud.integration-test.changelog isn't set to the changelog: run the tests with ./gradlew"
                            + " integrationTest");
        }
        return Path.of(path);
    }
}
