package org.ga4gh.refcloud.api.compute.wes;

import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static org.testng.Assert.assertEquals;
import static org.testng.Assert.assertTrue;

import com.jayway.jsonpath.JsonPath;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.LinkedHashMap;
import java.util.Map;
import org.ga4gh.refcloud.api.compute.run.ComputeRunStates;
import org.ga4gh.refcloud.api.testsupport.ApplicationIntegrationTest;
import org.ga4gh.refcloud.api.testsupport.TestConnections;
import org.ga4gh.refcloud.api.testsupport.TestRows;
import org.springframework.http.HttpHeaders;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.test.web.servlet.request.MockMultipartHttpServletRequestBuilder;
import org.testng.annotations.BeforeClass;
import org.testng.annotations.Test;

// WES through the whole application (deferred from spec 0008): POST /runs's checks, in the order WesRunService makes
// them, each refusal's status and message in the compute error format, and what a researcher can see and do with
// their runs. runs are recorded but never prepared or started (ApplicationIntegrationTest)
public class WesRunsIT extends ApplicationIntegrationTest {

    private static final String PLATFORM = "wes-test";

    private static final String RUNS = "/ga4gh/wes/" + PLATFORM + "/v1/runs";

    private static final String GENOMES_VISA = "ga4gh_visa:genomes";

    // drs:// URIs name this refcloud's DRS host (application.yml's ga4gh.refcloud.drs.host-domain)
    private static final String DRS = "drs://refcloud.ga4gh.localhost/";

    private static final Instant T0 = Instant.parse("2026-11-10T12:00:00Z");

    @BeforeClass
    public void platformsDataAndResearchers() throws Exception {
        rows.dataset("genomes");
        rows.datasetVisa(GENOMES_VISA, "genomes");
        rows.drsObject("small.bam", "genomes", 1000);
        // twice the connection's limit on a run's inputs
        rows.drsObject("huge.bam", "genomes", 2 * TestConnections.MAX_RUN_INPUTS_BYTES);
        rows.platform(PLATFORM, true, 2, new BigDecimal("10"));
        rows.platform("retired", false);

        String visa = TestRows.platformVisa(PLATFORM);
        // alice may use the platform and 1000 Genomes; bob only the platform
        rows.access("alice", visa, "Approved");
        rows.access("alice", GENOMES_VISA, "Approved");
        rows.access("bob", visa, "Approved");
        // dave is at the platform's limit of two runs at a time
        rows.access("dave", visa, "Approved");
        rows.run("dave-queued", PLATFORM, "dave", ComputeRunStates.QUEUED, T0);
        rows.run("dave-running", PLATFORM, "dave", ComputeRunStates.RUNNING, T0);
        // erin has used her 10 core-hours this month
        rows.access("erin", visa, "Approved");
        rows.task("erin-task", PLATFORM, "erin", null, "COMPLETE", new BigDecimal("10"), Instant.now(), T0);

        // lister has three runs, of which owner-run has files
        rows.access("lister", visa, "Approved");
        for (int i = 1; i <= 3; i++) {
            rows.run("lister-" + i, PLATFORM, "lister", ComputeRunStates.COMPLETE, T0.plus(i, ChronoUnit.MINUTES));
        }
        rows.access("owner", visa, "Approved");
        Path runDirectory = runFiles("owner-run");
        rows.run("owner-run", PLATFORM, "owner", ComputeRunStates.COMPLETE, T0, runDirectory.toString());
        rows.run(
                "owner-queued",
                PLATFORM,
                "owner",
                ComputeRunStates.QUEUED,
                T0,
                Files.createDirectories(STORAGE_ROOT.resolve("runs/owner-queued"))
                        .toString());
    }

    // a run's directory with an output, a file beside outputs/, and a link inside outputs/ that leads to it
    private static Path runFiles(String runId) throws Exception {
        Path directory = Files.createDirectories(STORAGE_ROOT.resolve("runs").resolve(runId));
        Path outputs = Files.createDirectories(directory.resolve("outputs"));
        Files.writeString(outputs.resolve("report.json"), "{\"md5\": \"abc\"}");
        Files.writeString(directory.resolve("secret.txt"), "not an output");
        Files.createSymbolicLink(outputs.resolve("escape"), Path.of("../secret.txt"));
        return directory;
    }

    // a valid request for drs-checksum on one input, with fields replaced (name, value, ...). replaced, not added:
    // MockMvc's param() adds a value, and Spring joins a field's values with commas
    private static MockMultipartHttpServletRequestBuilder submission(String userId, String input, String... changes) {
        Map<String, String> fields = new LinkedHashMap<>();
        fields.put("workflow_url", TestRows.DRS_CHECKSUM_URL);
        fields.put("workflow_type", "NFL");
        fields.put("workflow_type_version", "DSL2");
        fields.put("workflow_params", "{\"input\": \"" + input + "\"}");
        fields.put("tags", "{\"purpose\": \"integration test\"}");
        for (int i = 0; i < changes.length; i += 2) {
            fields.put(changes[i], changes[i + 1]);
        }
        MockMultipartHttpServletRequestBuilder request = multipart(RUNS);
        request.header(HttpHeaders.AUTHORIZATION, bearer(userId));
        fields.forEach(request::param);
        return request;
    }

    private static MockMultipartHttpServletRequestBuilder aliceSubmits(String... changes) {
        return submission("alice", DRS + "small.bam", changes);
    }

    private ResultActions refused(MockMultipartHttpServletRequestBuilder request, int status, String message)
            throws Exception {
        return mockMvc.perform(request)
                .andExpect(status().is(status))
                .andExpect(jsonPath("$.status_code").value(status))
                .andExpect(jsonPath("$.msg").value(containsString(message)));
    }

    @Test
    public void anAllowlistedWorkflowIsQueuedForPreparation() throws Exception {
        String body = mockMvc.perform(submission("alice", DRS + "small.bam"))
                .andExpect(status().isOk())
                .andReturn()
                .getResponse()
                .getContentAsString();
        String runId = JsonPath.read(body, "$.run_id");

        Map<String, Object> run = jdbc.queryForMap("""
                SELECT state, user_id, run_directory, jsonb_array_length(drs_inputs) AS inputs,
                    drs_inputs -> 0 ->> 'object_id' AS object_id, request -> 'tags' ->> 'purpose' AS purpose
                FROM compute_run WHERE id = ?
                """, runId);
        assertEquals(run.get("state"), ComputeRunStates.QUEUED);
        assertEquals(run.get("user_id"), "alice");
        assertEquals(run.get("inputs"), 1);
        assertEquals(run.get("object_id"), "small.bam");
        assertEquals(run.get("purpose"), "integration test");
        // its directory, in the connection's storage
        Path directory = Path.of((String) run.get("run_directory"));
        assertTrue(directory.startsWith(STORAGE_ROOT.resolve("runs")), directory.toString());
        assertTrue(Files.isDirectory(directory));
        verify(runPreparationService).prepareInBackground(runId);
    }

    @Test
    public void onlyAllowlistedWorkflowsRunAsTheAdminSetThemUp() throws Exception {
        refused(
                aliceSubmits("workflow_url", "https://github.com/someone/workflow"),
                400,
                "workflow_url 'https://github.com/someone/workflow' is not on this compute platform's workflow allowlist");
        refused(
                aliceSubmits("workflow_type_version", "DSL1"),
                400,
                "workflow_type / workflow_type_version is NFL / DSL2, not NFL / DSL1");
        refused(
                aliceSubmits("workflow_engine_parameters", "{\"-profile\": \"x\"}"),
                400,
                "workflow_engine_parameters are not supported");
        refused(aliceSubmits("workflow_engine", "cromwell"), 400, "runs workflows with nextflow, not cromwell");
        refused(
                submission("alice", DRS + "small.bam")
                        .file(new MockMultipartFile(
                                "workflow_attachment",
                                "main.nf",
                                "text/plain",
                                "workflow {}".getBytes(StandardCharsets.UTF_8))),
                400,
                "workflow_attachment is not supported");
    }

    @Test
    public void parametersCantNameStorageOrBeMalformed() throws Exception {
        refused(submission("alice", "s3://refcloud-integration-test/small.bam"), 400, "can't name storage locations");
        refused(aliceSubmits("workflow_params", "{not json"), 400, "workflow_params is not valid JSON");
        refused(aliceSubmits("workflow_params", "[1]"), 400, "workflow_params must be a JSON object");
        refused(aliceSubmits("tags", "{\"n\": 1}"), 400, "tags must map names to strings");
    }

    @Test
    public void inputsMustBeThisRefcloudsObjectsTheResearcherCanReadWithinTheLimit() throws Exception {
        refused(submission("alice", "drs://elsewhere.example.org/small.bam"), 400, "only this refcloud's DRS objects");
        refused(submission("bob", DRS + "small.bam"), 403, "you don't have access to DRS object");
        refused(
                submission("alice", DRS + "huge.bam"),
                400,
                "the run's DRS inputs add up to 2.00 GB, more than this compute platform's limit of 1 GB");
    }

    @Test
    public void perUserLimitsRefuseTheNextRun() throws Exception {
        refused(submission("dave", DRS + "small.bam"), 403, "you have 2 runs queued or running");
        refused(submission("erin", DRS + "small.bam"), 403, "you have used 10");
    }

    @Test
    public void disabledPlatformsTakeNoRuns() throws Exception {
        mockMvc.perform(submission("alice", DRS + "small.bam").with(request -> {
                    request.setRequestURI("/ga4gh/wes/retired/v1/runs");
                    return request;
                }))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.msg").value("no compute platform with ID 'retired'"));
    }

    @Test
    public void researchersSeeOnlyTheirOwnRunsNewestFirst() throws Exception {
        String first = mockMvc.perform(
                        get(RUNS).param("page_size", "2").header(HttpHeaders.AUTHORIZATION, bearer("lister")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.runs[0].run_id").value("lister-3"))
                .andExpect(jsonPath("$.runs[1].run_id").value("lister-2"))
                .andReturn()
                .getResponse()
                .getContentAsString();
        String next = JsonPath.read(first, "$.next_page_token");
        mockMvc.perform(get(RUNS)
                        .param("page_size", "2")
                        .param("page_token", next)
                        .header(HttpHeaders.AUTHORIZATION, bearer("lister")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.runs.length()").value(1))
                .andExpect(jsonPath("$.runs[0].run_id").value("lister-1"))
                .andExpect(jsonPath("$.next_page_token").value(""));

        mockMvc.perform(get(RUNS).header(HttpHeaders.AUTHORIZATION, bearer("bob")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.runs.length()").value(0));
        // anyone else's run is reported as not found
        mockMvc.perform(get(RUNS + "/lister-1").header(HttpHeaders.AUTHORIZATION, bearer("bob")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.status_code").value(404));
        mockMvc.perform(get(RUNS + "/lister-1/status").header(HttpHeaders.AUTHORIZATION, bearer("lister")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.state").value(ComputeRunStates.COMPLETE));
    }

    @Test
    public void outputsAreServedOnlyFromInsideTheRunsOutputs() throws Exception {
        String run = RUNS + "/owner-run";
        mockMvc.perform(get(run + "/outputs/report.json").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isOk())
                .andExpect(content().string("{\"md5\": \"abc\"}"));
        // a link out of outputs/, a path that climbs out of it (refused by Spring Security's firewall before it
        // reaches WES), and a missing file
        mockMvc.perform(get(run + "/outputs/escape").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isNotFound());
        mockMvc.perform(get(run + "/outputs/../secret.txt").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().is4xxClientError())
                .andExpect(content().string(not(containsString("not an output"))));
        mockMvc.perform(get(run + "/outputs/missing.json").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.msg").value("the run has no output 'missing.json'"));
        // nor to anyone else
        mockMvc.perform(get(run + "/outputs/report.json").header(HttpHeaders.AUTHORIZATION, bearer("bob")))
                .andExpect(status().isNotFound());

        // logs: empty until the engine writes them; only stdout and stderr
        mockMvc.perform(get(run + "/logs/stdout").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isOk())
                .andExpect(content().string(""));
        mockMvc.perform(get(run + "/logs/secret").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isNotFound());
    }

    @Test
    public void ownersCancelTheirRuns() throws Exception {
        mockMvc.perform(post(RUNS + "/owner-queued/cancel").header(HttpHeaders.AUTHORIZATION, bearer("bob")))
                .andExpect(status().isNotFound());
        mockMvc.perform(post(RUNS + "/owner-queued/cancel").header(HttpHeaders.AUTHORIZATION, bearer("owner")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.run_id").value("owner-queued"));
        // a queued run hasn't started, so it ends at once
        assertEquals(
                jdbc.queryForObject("SELECT state FROM compute_run WHERE id = 'owner-queued'", String.class),
                ComputeRunStates.CANCELED);
    }
}
