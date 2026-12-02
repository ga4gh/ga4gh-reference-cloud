package org.ga4gh.refcloud.api.compute.storage;

import static org.testng.Assert.assertEquals;
import static org.testng.Assert.assertFalse;
import static org.testng.Assert.assertTrue;

import java.io.IOException;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Set;
import org.ga4gh.refcloud.api.compute.ComputeConfig;
import org.testng.annotations.AfterMethod;
import org.testng.annotations.BeforeMethod;
import org.testng.annotations.Test;

// the sweep of runs whose compute_run row is gone (spec 0016), against both storage types
public class OrphanedRunFilesSweeperTest {

    private static final Instant NOW = Instant.parse("2026-12-01T12:00:00Z");

    // the grace period's cutoff: runs changed after it are kept
    private static final Instant CUTOFF = NOW.minus(Duration.ofHours(1));

    private static final Instant OLD = NOW.minus(Duration.ofHours(3));

    private Path directory;

    private SharedFilesystemRunStorage filesystem;

    private FakeS3Client s3;

    private S3RunStorage bucket;

    @BeforeMethod
    public void setUp() throws IOException {
        directory = Files.createTempDirectory("orphaned-run-files-sweeper-test");
        filesystem = new SharedFilesystemRunStorage(directory);
        s3 = new FakeS3Client();
        bucket = new S3RunStorage(
                new ComputeConfig.Storage(
                        ComputeConfig.StorageType.S3,
                        null,
                        "refcloud-compute",
                        "ref/",
                        "us-east-1",
                        null,
                        null,
                        true,
                        null,
                        null,
                        "arn:aws:iam::123456789012:role/run",
                        null),
                () -> s3,
                FakeStsClient::new,
                4);
    }

    @AfterMethod(alwaysRun = true)
    public void tearDown() throws IOException {
        SharedFilesystemRunStorage.deleteRecursively(directory);
    }

    // a filesystem run, every file and directory in it last changed at modified
    private String filesystemRun(String runId, Instant modified) throws IOException {
        String location = filesystem.allocate(runId);
        Files.writeString(Path.of(location, "outputs", "report.json"), "{}");
        try (var paths = Files.walk(Path.of(location))) {
            for (Path path : paths.toList()) {
                Files.setLastModifiedTime(path, FileTime.from(modified));
            }
        }
        return location;
    }

    private String bucketRun(String runId, Instant modified) {
        String key = "refcloud-compute/ref/runs/" + runId + "/outputs/report.json";
        s3.objects.put(key, "{}".getBytes(StandardCharsets.UTF_8));
        s3.modified.put(key, modified);
        return bucket.allocate(runId);
    }

    @Test
    public void runsWithoutARowAreDeletedOnceUnchangedForTheGracePeriod() throws IOException {
        String orphan = filesystemRun("orphan", OLD);
        String live = filesystemRun("live", OLD);
        String recent = filesystemRun("recent", NOW.minus(Duration.ofMinutes(5)));

        List<String> deleted = OrphanedRunFilesSweeper.sweep(List.of(filesystem), Set.of(live)::contains, CUTOFF);

        assertEquals(deleted, List.of(orphan));
        assertFalse(Files.exists(Path.of(orphan)));
        // a run with a row, and one that may still be being submitted, are kept
        assertTrue(Files.exists(Path.of(live)));
        assertTrue(Files.exists(Path.of(recent)));
    }

    @Test
    public void s3RunsToo() {
        String orphan = bucketRun("orphan", OLD);
        String live = bucketRun("live", OLD);
        bucketRun("recent", NOW.minus(Duration.ofMinutes(5)));

        List<String> deleted = OrphanedRunFilesSweeper.sweep(List.of(bucket), Set.of(live)::contains, CUTOFF);

        assertEquals(deleted, List.of(orphan));
        assertEquals(
                s3.objects.keySet(),
                Set.of(
                        "refcloud-compute/ref/runs/live/outputs/report.json",
                        "refcloud-compute/ref/runs/recent/outputs/report.json"));
    }

    @Test
    public void aRunIsKeptWhileAnyRowHasItsLocation() throws IOException {
        // two connections sharing storage: the row may belong to either, so rows are checked across all of them
        String shared = filesystemRun("shared", OLD);
        List<String> deleted =
                OrphanedRunFilesSweeper.sweep(List.of(filesystem, filesystem), Set.of(shared)::contains, CUTOFF);
        assertEquals(deleted, List.of());
    }

    @Test
    public void aStorageThatCantBeListedIsSkipped() throws IOException {
        String orphan = filesystemRun("orphan", OLD);
        RunStorage broken = replacing(filesystem, "listRuns", arguments -> {
            throw new IOException("storage unreachable");
        });

        List<String> deleted = OrphanedRunFilesSweeper.sweep(List.of(broken, filesystem), location -> false, CUTOFF);

        assertEquals(deleted, List.of(orphan));
    }

    @Test
    public void aRunThatCantBeDeletedIsSkipped() throws IOException {
        String first = filesystemRun("a", OLD);
        String second = filesystemRun("b", OLD);
        RunStorage refusing = replacing(filesystem, "deleteRun", arguments -> {
            if (arguments[0].equals(first)) {
                throw new IOException("permission denied");
            }
            filesystem.deleteRun((String) arguments[0]);
            return null;
        });

        List<String> deleted = OrphanedRunFilesSweeper.sweep(List.of(refusing), location -> false, CUTOFF);

        assertEquals(deleted, List.of(second));
        assertTrue(Files.exists(Path.of(first)));
    }

    private interface Replacement {
        Object call(Object[] arguments) throws Exception;
    }

    // a storage that forwards every call to another, except one method a test replaces
    private static RunStorage replacing(RunStorage delegate, String method, Replacement replacement) {
        return (RunStorage) Proxy.newProxyInstance(
                RunStorage.class.getClassLoader(), new Class<?>[] {RunStorage.class}, (proxy, called, arguments) -> {
                    if (called.getName().equals(method)) {
                        return replacement.call(arguments);
                    }
                    try {
                        return called.invoke(delegate, arguments);
                    } catch (InvocationTargetException exception) {
                        throw exception.getCause();
                    }
                });
    }
}
