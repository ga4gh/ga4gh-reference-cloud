package org.ga4gh.refcloud.api.compute;

import static org.testng.Assert.assertEquals;
import static org.testng.Assert.assertFalse;
import static org.testng.Assert.assertTrue;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.ga4gh.refcloud.api.compute.platform.ComputePlatform;
import org.ga4gh.refcloud.api.compute.platform.ComputePlatformRepository;
import org.ga4gh.refcloud.api.compute.run.ComputeRun;
import org.ga4gh.refcloud.api.compute.run.ComputeRunRepository;
import org.ga4gh.refcloud.api.compute.run.ComputeRunStates;
import org.ga4gh.refcloud.api.compute.task.ComputeTask;
import org.ga4gh.refcloud.api.compute.task.ComputeTaskRepository;
import org.ga4gh.refcloud.api.compute.task.ComputeTaskStates;
import org.ga4gh.refcloud.api.passport.passportuservisaassertion.PassportVisaAssertionStatus;
import org.ga4gh.refcloud.api.testsupport.RepositoryIntegrationTest;
import org.ga4gh.refcloud.api.testsupport.TestConnections;
import org.ga4gh.refcloud.api.testsupport.TestRows;
import org.springframework.beans.factory.annotation.Autowired;
import org.testng.annotations.Test;

// the compute repositories' queries (deferred from spec 0008): keyset paging, the per-user and connection-wide sums
// and counts, and the visa lookup, against the real schema
public class ComputeRepositoriesIT extends RepositoryIntegrationTest {

    private static final Instant T0 = Instant.parse("2026-11-10T12:00:00Z");

    // TES task states (ComputeTaskStates names only those core-api sets itself)
    private static final String TASK_COMPLETE = "COMPLETE";

    private static final String TASK_RUNNING = "RUNNING";

    @Autowired
    private ComputeRunRepository runs;

    @Autowired
    private ComputeTaskRepository tasks;

    @Autowired
    private ComputePlatformRepository platforms;

    private static List<String> ids(List<ComputeRun> page) {
        return page.stream().map(ComputeRun::getId).toList();
    }

    private static List<String> taskIds(List<ComputeTask> page) {
        return page.stream().map(ComputeTask::getId).toList();
    }

    // a platform on another connection (the admin CLI only registers platforms on configured connections, but the
    // column is plain text)
    private void otherConnectionPlatform(String id) {
        jdbcTemplate.update(
                "INSERT INTO compute_platform (id, name, description, connection_key) VALUES (?, ?, 'x', 'other')",
                id,
                "Platform " + id);
    }

    @Test
    public void runPagesAreNewestFirstAndKeysetPaged() {
        rows.platform("p1", true);
        rows.platform("p2", true);
        for (int i = 1; i <= 5; i++) {
            rows.run("r" + i, "p1", "alice", ComputeRunStates.COMPLETE, T0.plus(i, ChronoUnit.MINUTES));
        }
        // the same created_at as r5: ties go by id, descending
        rows.run("r6", "p1", "alice", ComputeRunStates.COMPLETE, T0.plus(5, ChronoUnit.MINUTES));
        rows.run("bob1", "p1", "bob", ComputeRunStates.COMPLETE, T0.plus(9, ChronoUnit.MINUTES));
        rows.run("other1", "p2", "alice", ComputeRunStates.COMPLETE, T0.plus(9, ChronoUnit.MINUTES));

        List<ComputeRun> first = runs.findPage("p1", "alice", null, null, 3);
        assertEquals(ids(first), List.of("r6", "r5", "r4"));
        ComputeRun last = first.get(2);
        List<ComputeRun> second = runs.findPage("p1", "alice", last.getCreatedAt(), last.getId(), 3);
        assertEquals(ids(second), List.of("r3", "r2", "r1"));
        last = second.get(2);
        assertEquals(runs.findPage("p1", "alice", last.getCreatedAt(), last.getId(), 3), List.of());

        // the tie: after r6 comes r5, with the same created_at
        ComputeRun r6 = first.get(0);
        assertEquals(ids(runs.findPage("p1", "alice", r6.getCreatedAt(), r6.getId(), 1)), List.of("r5"));
    }

    @Test
    public void runCountsAndConnectionQueries() {
        rows.platform("p1", true);
        rows.platform("p2", false);
        otherConnectionPlatform("elsewhere");
        rows.run("queued", "p1", "alice", ComputeRunStates.QUEUED, T0.plusSeconds(3));
        rows.run("running", "p2", "alice", ComputeRunStates.RUNNING, T0.plusSeconds(1));
        rows.run("done", "p1", "alice", ComputeRunStates.COMPLETE, T0);
        rows.run("bobs", "p1", "bob", ComputeRunStates.RUNNING, T0.plusSeconds(2));
        rows.run("far", "elsewhere", "alice", ComputeRunStates.RUNNING, T0);

        List<String> counted = List.of(ComputeRunStates.QUEUED, ComputeRunStates.RUNNING);
        assertEquals(runs.countByComputePlatformIdAndUserIdAndStateIn("p1", "alice", counted), 1);
        assertEquals(runs.countByComputePlatformIdAndUserIdAndStateIn("p2", "alice", counted), 1);

        Map<Object, Object> byState = runs.countByState("p1").stream()
                .collect(Collectors.toMap(row -> row[0], row -> ((Number) row[1]).longValue()));
        assertEquals(
                byState,
                Map.of(ComputeRunStates.QUEUED, 1L, ComputeRunStates.COMPLETE, 1L, ComputeRunStates.RUNNING, 1L));

        // every platform on the connection (enabled or not), oldest first; not the other connection's
        assertEquals(
                ids(runs.findByConnectionAndStates(TestConnections.CONNECTION, ComputeRunStates.ACTIVE)),
                List.of("running", "bobs"));
        assertEquals(
                ids(runs.findByConnectionAndStates(TestConnections.CONNECTION, counted)),
                List.of("running", "bobs", "queued"));

        assertTrue(runs.existsByRunDirectory("/runs/queued"));
        assertFalse(runs.existsByRunDirectory("/runs/nothing"));
        assertEquals(ids(runs.findByStateAndPreparedAtIsNull(ComputeRunStates.QUEUED)), List.of("queued"));
    }

    @Test
    public void runTokensFindOnlyActiveRuns() {
        rows.platform("p1", true);
        rows.run("active", "p1", "alice", ComputeRunStates.RUNNING, T0);
        rows.run("ended", "p1", "alice", ComputeRunStates.COMPLETE, T0);
        jdbcTemplate.update("UPDATE compute_run SET token_hash = 'hash-' || id");

        assertEquals(
                runs.findByTokenHashAndStateIn("hash-active", ComputeRunStates.ACTIVE)
                        .map(ComputeRun::getId)
                        .orElseThrow(),
                "active");
        assertTrue(runs.findByTokenHashAndStateIn("hash-ended", ComputeRunStates.ACTIVE)
                .isEmpty());
    }

    @Test
    public void quotaSumsCountTasksThatEndedSinceTheStart() {
        rows.platform("p1", true);
        rows.platform("p2", true);
        otherConnectionPlatform("elsewhere");
        Instant monthStart = Instant.parse("2026-11-01T00:00:00Z");
        String complete = TASK_COMPLETE;
        rows.task("a1", "p1", "alice", null, complete, new BigDecimal("1.5"), monthStart, T0);
        rows.task("a2", "p1", "alice", null, complete, new BigDecimal("2.25"), T0, T0);
        // ended before the month: not counted
        rows.task("a3", "p1", "alice", null, complete, new BigDecimal("100"), monthStart.minusSeconds(1), T0);
        // not ended (no core-hours yet)
        rows.task("a4", "p1", "alice", null, TASK_RUNNING, null, null, T0);
        rows.task("a5", "p2", "alice", null, complete, new BigDecimal("4"), T0, T0);
        rows.task("b1", "p1", "bob", null, complete, new BigDecimal("8"), T0, T0);
        rows.task("far", "elsewhere", "alice", null, complete, new BigDecimal("16"), T0, T0);

        assertEquals(tasks.sumUserCoreHoursSince("p1", "alice", monthStart).compareTo(new BigDecimal("3.75")), 0);
        assertEquals(tasks.sumUserCoreHoursSince("p1", "nobody", monthStart).compareTo(BigDecimal.ZERO), 0);
        // everyone, on every platform of the connection
        assertEquals(
                tasks.sumConnectionCoreHoursSince(TestConnections.CONNECTION, monthStart)
                        .compareTo(new BigDecimal("15.75")),
                0);
    }

    @Test
    public void taskPagesFilterByOwnerStateNameAndTag() {
        rows.platform("p1", true);
        rows.run("run1", "p1", "alice", ComputeRunStates.RUNNING, T0);
        for (int i = 1; i <= 4; i++) {
            rows.task(
                    "t" + i,
                    "p1",
                    "alice",
                    i <= 2 ? "run1" : null,
                    i == 4 ? TASK_RUNNING : TASK_COMPLETE,
                    null,
                    null,
                    T0.plus(i, ChronoUnit.MINUTES));
        }
        rows.task("b1", "p1", "bob", null, TASK_COMPLETE, null, null, T0);
        jdbcTemplate.update("UPDATE compute_task SET request = '{\"tags\": {\"stage\": \"align\"}}' WHERE id = 't3'");

        List<ComputeTask> first = tasks.findPage("p1", "alice", null, null, null, null, null, null, null, 3);
        assertEquals(taskIds(first), List.of("t4", "t3", "t2"));
        ComputeTask last = first.get(2);
        assertEquals(
                taskIds(tasks.findPage(
                        "p1", "alice", null, null, null, null, null, last.getCreatedAt(), last.getId(), 3)),
                List.of("t1"));

        // a run sees its own tasks
        assertEquals(
                taskIds(tasks.findPage("p1", null, "run1", null, null, null, null, null, null, 10)),
                List.of("t2", "t1"));
        assertEquals(
                taskIds(tasks.findPage("p1", "alice", null, TASK_RUNNING, null, null, null, null, null, 10)),
                List.of("t4"));
        assertEquals(
                taskIds(tasks.findPage("p1", "alice", null, null, "task t1", null, null, null, null, 10)),
                List.of("t1"));
        assertEquals(
                taskIds(tasks.findPage("p1", "alice", null, null, null, "stage", null, null, null, 10)), List.of("t3"));
        assertEquals(
                taskIds(tasks.findPage("p1", "alice", null, null, null, "stage", "align", null, null, 10)),
                List.of("t3"));
        assertEquals(
                taskIds(tasks.findPage("p1", "alice", null, null, null, "stage", "sort", null, null, 10)), List.of());

        assertTrue(tasks.findByIdAndComputePlatformId("t1", "p1").isPresent());
        assertTrue(tasks.findByIdAndComputePlatformId("t1", "p2").isEmpty());
        assertEquals(taskIds(tasks.findByRunIdAndStateNotIn("run1", List.of(TASK_COMPLETE))), List.of());
    }

    @Test
    public void inFlightAndWaitingTasksArePerConnection() {
        rows.platform("p1", true);
        otherConnectionPlatform("elsewhere");
        rows.task("waiting", "p1", "alice", null, ComputeTaskStates.QUEUED, null, null, T0);
        rows.task("forwarded", "p1", "alice", null, TASK_RUNNING, null, null, T0);
        rows.task("finished", "p1", "alice", null, TASK_COMPLETE, null, null, T0);
        rows.task("far", "elsewhere", "alice", null, ComputeTaskStates.QUEUED, null, null, T0);
        jdbcTemplate.update(
                "UPDATE compute_task SET executor_task_id = 'funnel-' || id WHERE id IN ('forwarded', 'finished')");

        assertEquals(taskIds(tasks.findWaiting(TestConnections.CONNECTION)), List.of("waiting"));
        assertEquals(
                taskIds(tasks.findInFlight(TestConnections.CONNECTION, ComputeTaskStates.TERMINAL)),
                List.of("forwarded"));
    }

    @Test
    public void platformsAndTheirVisas() {
        rows.platform("on", true);
        rows.platform("off", false);
        rows.dataset("genomes");
        rows.datasetVisa("ga4gh_visa:genomes", "genomes");
        rows.access("alice", TestRows.platformVisa("on"), "Approved");
        rows.access("alice", "ga4gh_visa:genomes", "Approved");
        rows.access("bob", TestRows.platformVisa("on"), "Requested");

        assertTrue(platforms.findByIdAndEnabledTrue("on").isPresent());
        assertTrue(platforms.findByIdAndEnabledTrue("off").isEmpty());
        assertEquals(
                platforms.findAllByEnabledTrueOrderByIdAsc().stream()
                        .map(ComputePlatform::getId)
                        .toList(),
                List.of("on"));

        PassportVisaAssertionStatus approved = PassportVisaAssertionStatus.Approved;
        assertTrue(platforms.hasVisaAssertion("alice", "on", approved));
        assertFalse(platforms.hasVisaAssertion("alice", "off", approved));
        assertFalse(platforms.hasVisaAssertion("bob", "on", approved));
        assertTrue(platforms.hasVisaAssertion("bob", "on", PassportVisaAssertionStatus.Requested));
        assertEquals(platforms.findById("on").orElseThrow().getPassportVisa().getId(), TestRows.platformVisa("on"));
    }
}
