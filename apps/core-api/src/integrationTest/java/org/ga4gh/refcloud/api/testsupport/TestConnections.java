package org.ga4gh.refcloud.api.testsupport;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.stream.Stream;

// the compute connections file the integration tests boot core-api with: one shared-filesystem connection whose
// storage is under build/, never deploy/local/compute/connections.yml. booted against the test database with the local
// file, core-api's run-file sweep would treat the local runs' files as orphaned (spec 0016, Task 3, decision 7).
// build.gradle sets REFCLOUD_COMPUTE_CONNECTIONS_FILE (which application.yml imports) for the test JVM, so it's set
// before anything starts; this writes the file there
public final class TestConnections {

    public static final String CONNECTION = "integration-test";

    // the connection's limit on a run's DRS inputs (GB = 10^9 bytes)
    public static final long MAX_RUN_INPUTS_BYTES = 1_000_000_000L;

    private static final String PROPERTY = "REFCLOUD_COMPUTE_CONNECTIONS_FILE";

    // the engine is never started (the tests mock HostProcessRunner and run preparation), and nothing listens on the
    // executor's port (9, discard): the health check is mocked
    private static final String CONNECTIONS = """
            ga4gh:
              refcloud:
                compute:
                  connections:
                    %s:
                      type: nextflow-funnel-docker
                      engine:
                        nextflow-executable: nextflow
                        nextflow-version: 26.10.5
                        nf-ga4gh-version: 1.5.0
                      executor:
                        tes-url: http://127.0.0.1:9
                      storage:
                        type: shared-filesystem
                        root: runs
                      limits:
                        max-concurrent-runs: 4
                        max-tasks-in-flight: 8
                        max-cpu-cores-in-flight: 8
                        max-memory-gb-in-flight: 8
                        max-task-cpu-cores: 4
                        max-task-memory-gb: 4
                        max-task-disk-gb: 20
                        max-run-duration-seconds: 3600
                        default-task-cpu-cores: 1
                        default-task-memory-gb: 1
                        max-run-inputs-gb: 1
            """.formatted(CONNECTION);

    private static Path storageRoot;

    private TestConnections() {}

    // writes the file (and an empty storage root beside it), once
    public static synchronized Path write() {
        if (storageRoot != null) {
            return storageRoot;
        }
        String value = System.getProperty(PROPERTY);
        if (value == null || !value.contains("/build/")) {
            throw new IllegalStateException(PROPERTY + " must name a file under build/ (build.gradle sets it): run the"
                    + " tests with ./gradlew integrationTest");
        }
        Path file = Path.of(value).toAbsolutePath();
        Path root = file.resolveSibling("runs");
        try {
            deleteRecursively(root);
            Files.createDirectories(root);
            Files.writeString(file, CONNECTIONS);
        } catch (IOException exception) {
            throw new UncheckedIOException("could not write the test connections file", exception);
        }
        storageRoot = root;
        return storageRoot;
    }

    private static void deleteRecursively(Path directory) throws IOException {
        if (!Files.exists(directory)) {
            return;
        }
        try (Stream<Path> paths = Files.walk(directory)) {
            for (Path path : paths.sorted(Comparator.reverseOrder()).toList()) {
                Files.delete(path);
            }
        }
    }
}
