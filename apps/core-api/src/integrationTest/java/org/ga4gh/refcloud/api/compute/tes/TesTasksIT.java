package org.ga4gh.refcloud.api.compute.tes;

import static org.hamcrest.Matchers.allOf;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasItems;
import static org.hamcrest.Matchers.not;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.testng.Assert.assertEquals;

import com.jayway.jsonpath.JsonPath;
import java.nio.file.Files;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Map;
import org.ga4gh.refcloud.api.compute.run.ComputeRunStates;
import org.ga4gh.refcloud.api.compute.run.RunTokens;
import org.ga4gh.refcloud.api.testsupport.ApplicationIntegrationTest;
import org.ga4gh.refcloud.api.testsupport.TestRows;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.testng.annotations.BeforeClass;
import org.testng.annotations.Test;

// TES through the whole application: researchers read the tasks run for them but can't create any; a run's token
// creates tasks only with files inside the run's directory, sees only its own run's tasks, and works only while the
// run is active. (no dependsOnMethods: TestNG runs dependent tests after every other class's, whose resets remove
// these rows)
public class TesTasksIT extends ApplicationIntegrationTest {

    private static final String PLATFORM = "tes-test";

    private static final String TASKS = "/ga4gh/tes/" + PLATFORM + "/v1/tasks";

    private static final Instant T0 = Instant.parse("2026-11-10T12:00:00Z");

    private String runDirectory;

    private String runToken;

    private String endedRunToken;

    @BeforeClass
    public void runsAndTasks() throws Exception {
        rows.platform(PLATFORM, true);
        rows.access("alice", TestRows.platformVisa(PLATFORM), "Approved");
        rows.access("bob", TestRows.platformVisa(PLATFORM), "Approved");
        rows.access("carol", TestRows.platformVisa(PLATFORM), "Requested");

        // alice's run, active, holding a run token
        runDirectory =
                Files.createDirectories(STORAGE_ROOT.resolve("runs/tes-run")).toString();
        rows.run("tes-run", PLATFORM, "alice", ComputeRunStates.RUNNING, T0, runDirectory);
        runToken = RunTokens.mint();
        jdbc.update("UPDATE compute_run SET token_hash = ? WHERE id = 'tes-run'", RunTokens.hash(runToken));
        rows.run("tes-ended", PLATFORM, "alice", ComputeRunStates.COMPLETE, T0, runDirectory + "-ended");
        endedRunToken = RunTokens.mint();
        jdbc.update("UPDATE compute_run SET token_hash = ? WHERE id = 'tes-ended'", RunTokens.hash(endedRunToken));

        rows.task("run-task", PLATFORM, "alice", "tes-run", "RUNNING", null, null, T0.plus(3, ChronoUnit.MINUTES));
        rows.task("alice-old", PLATFORM, "alice", null, "COMPLETE", null, null, T0.plus(1, ChronoUnit.MINUTES));
        rows.task("bob-task", PLATFORM, "bob", null, "COMPLETE", null, null, T0.plus(2, ChronoUnit.MINUTES));
    }

    // a TES task writing one output at this url
    private static String taskWritingTo(String url) {
        return """
                {"name": "integration", "executors": [{"image": "alpine:3", "command": ["true"]}],
                 "outputs": [{"url": "%s", "path": "/out.txt"}]}
                """.formatted(url);
    }

    @Test
    public void researchersReadTheirTasksButCantCreateAny() throws Exception {
        mockMvc.perform(post(TASKS)
                        .header(HttpHeaders.AUTHORIZATION, bearer("alice"))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(taskWritingTo(runDirectory + "/out.txt")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.msg").value(containsString("researchers can't create TES tasks")));

        // every task run for them, their runs' included; nobody else's (another test adds a task to the run)
        mockMvc.perform(get(TASKS).header(HttpHeaders.AUTHORIZATION, bearer("alice")))
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.tasks[*].id", allOf(hasItems("run-task", "alice-old"), not(hasItem("bob-task")))));
        mockMvc.perform(get(TASKS + "/bob-task").header(HttpHeaders.AUTHORIZATION, bearer("alice")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.status_code").value(404));
        mockMvc.perform(get(TASKS + "/alice-old").header(HttpHeaders.AUTHORIZATION, bearer("alice")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value("alice-old"));

        mockMvc.perform(get(TASKS)).andExpect(status().isUnauthorized());
        mockMvc.perform(get(TASKS).header(HttpHeaders.AUTHORIZATION, bearer("carol")))
                .andExpect(status().isForbidden());
    }

    @Test
    public void aRunsTokenSeesOnlyItsRunsTasks() throws Exception {
        mockMvc.perform(get(TASKS).header(HttpHeaders.AUTHORIZATION, "Bearer " + runToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath(
                        "$.tasks[*].id",
                        allOf(hasItem("run-task"), not(hasItem("alice-old")), not(hasItem("bob-task")))));
        // alice's own task, not the run's
        mockMvc.perform(get(TASKS + "/alice-old").header(HttpHeaders.AUTHORIZATION, "Bearer " + runToken))
                .andExpect(status().isNotFound());
        // another platform's TES: the token is valid, but only for its own run's platform
        rows.platform("tes-other", true);
        mockMvc.perform(get("/ga4gh/tes/tes-other/v1/tasks").header(HttpHeaders.AUTHORIZATION, "Bearer " + runToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.msg").value("access to this compute platform has not been approved"));
    }

    @Test
    public void aRunsTasksKeepTheirFilesInsideTheRunsDirectory() throws Exception {
        for (String outside :
                new String[] {"/etc/passwd", runDirectory + "/../elsewhere/out.txt", "file:///tmp/out.txt"}) {
            mockMvc.perform(post(TASKS)
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + runToken)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(taskWritingTo(outside)))
                    .andExpect(status().isBadRequest())
                    .andExpect(jsonPath("$.msg").value(containsString("is outside the run's directory")));
        }

        // inside: recorded for the run (nothing listens at the test executor, so it stays queued)
        String body = mockMvc.perform(post(TASKS)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + runToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(taskWritingTo(runDirectory + "/work/out.txt")))
                .andExpect(status().isOk())
                .andReturn()
                .getResponse()
                .getContentAsString();
        String taskId = JsonPath.read(body, "$.id");
        Map<String, Object> task =
                jdbc.queryForMap("SELECT user_id, run_id, state FROM compute_task WHERE id = ?", taskId);
        assertEquals(task.get("user_id"), "alice");
        assertEquals(task.get("run_id"), "tes-run");
        assertEquals(task.get("state"), "QUEUED");
    }

    // a run that has ended, its token's hash still recorded: only an active run's token works
    @Test
    public void anEndedRunsTokenDoesntWork() throws Exception {
        mockMvc.perform(get(TASKS).header(HttpHeaders.AUTHORIZATION, "Bearer " + endedRunToken))
                .andExpect(status().isUnauthorized());
    }
}
