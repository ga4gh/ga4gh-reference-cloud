package org.ga4gh.refcloud.api.security;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;
import org.ga4gh.refcloud.api.compute.run.RunTokens;
import org.ga4gh.refcloud.api.testsupport.ApplicationIntegrationTest;
import org.ga4gh.refcloud.api.testsupport.TestJwks;
import org.ga4gh.refcloud.api.testsupport.TestRows;
import org.springframework.http.HttpHeaders;
import org.testng.annotations.BeforeClass;
import org.testng.annotations.Test;

// SecurityConfig's chains end to end (the scratch check from spec 0008, kept): which paths are public, which need a
// passport (signed by the JWKS core-api trusts, from its issuer, unexpired), which take a run token, and what each
// refusal looks like. passports are checked against the database (an approved request for the visa) on every request
public class SecurityChainsIT extends ApplicationIntegrationTest {

    private static final String GATED_VISA = "ga4gh_visa:gated";

    @BeforeClass
    public void accessRequests() {
        rows.dataset("open");
        rows.drsObject("open-object", "open", 10);
        rows.dataset("gated");
        rows.datasetVisa(GATED_VISA, "gated");
        rows.drsObject("gated-object", "gated", 1000);
        rows.access("approved", GATED_VISA, "Approved");
        rows.access("requested", GATED_VISA, "Requested");
        rows.platform("p1", true);
        rows.access("approved", TestRows.platformVisa("p1"), "Approved");
    }

    @Test
    public void serviceDescriptionsAndProbesArePublic() throws Exception {
        for (String path : List.of(
                "/ga4gh/drs/v1/service-info",
                "/ga4gh/refget/v2/sequence/service-info",
                "/ga4gh/data-connect/v1/service-info",
                "/ga4gh/service-registry/v1/service-info",
                "/ga4gh/service-registry/v1/services",
                "/ga4gh/tes/p1/v1/service-info",
                "/actuator/health/liveness",
                "/actuator/health/readiness")) {
            mockMvc.perform(get(path)).andExpect(status().isOk());
        }
        mockMvc.perform(get("/ga4gh/wes/p1/v1/service-info"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.health.status").value("healthy"));
    }

    @Test
    public void drsServesOpenDataToAnyoneAndGatedDataToApprovedResearchers() throws Exception {
        mockMvc.perform(get("/ga4gh/drs/v1/objects/open-object"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value("open-object"));
        mockMvc.perform(get("/ga4gh/drs/v1/objects/gated-object")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/ga4gh/drs/v1/objects/gated-object")
                        .header(HttpHeaders.AUTHORIZATION, bearer("requested")))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/ga4gh/drs/v1/objects/gated-object").header(HttpHeaders.AUTHORIZATION, bearer("approved")))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value("gated-object"));
    }

    @Test
    public void passportsMustBeSignedByTheIssuerAndUnexpired() throws Exception {
        for (String token : List.of(
                TestJwks.expiredToken("approved"),
                TestJwks.forgedToken("approved"),
                TestJwks.tokenFromIssuer("https://elsewhere.example.org", "approved"),
                "not-a-jwt")) {
            mockMvc.perform(get("/ga4gh/drs/v1/objects/gated-object")
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                    .andExpect(status().isUnauthorized());
        }
    }

    @Test
    public void dataConnectRefusesABadPassportInItsOwnErrorFormat() throws Exception {
        mockMvc.perform(get("/ga4gh/data-connect/v1/tables")).andExpect(status().isOk());
        mockMvc.perform(get("/ga4gh/data-connect/v1/tables")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + TestJwks.forgedToken("approved")))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.errors[0].title").value("Unauthorized"))
                .andExpect(jsonPath("$.errors[0].detail").value("the bearer token is invalid or expired"));
    }

    @Test
    public void everythingElseNeedsAPassport() throws Exception {
        mockMvc.perform(get("/no-such-endpoint")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/actuator/health")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/no-such-endpoint").header(HttpHeaders.AUTHORIZATION, bearer("approved")))
                .andExpect(status().isNotFound());
    }

    @Test
    public void kratosWebhookNeedsItsBasicAuthCredentials() throws Exception {
        mockMvc.perform(post("/webhook/kratos/registration")
                        .contentType("application/json")
                        .content("{}"))
                .andExpect(status().isUnauthorized());
        // a passport isn't the webhook's credential
        mockMvc.perform(post("/webhook/kratos/registration")
                        .header(HttpHeaders.AUTHORIZATION, bearer("approved"))
                        .contentType("application/json")
                        .content("{}"))
                .andExpect(status().isUnauthorized());
    }

    @Test
    public void computeNeedsAnApprovedPassportAndNeverAcceptsARunTokenOnWes() throws Exception {
        mockMvc.perform(get("/ga4gh/wes/p1/v1/runs")).andExpect(status().isUnauthorized());
        mockMvc.perform(get("/ga4gh/wes/p1/v1/runs").header(HttpHeaders.AUTHORIZATION, bearer("requested")))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.msg").value("access to this compute platform has not been approved"))
                .andExpect(jsonPath("$.status_code").value(403));
        mockMvc.perform(get("/ga4gh/wes/p1/v1/runs").header(HttpHeaders.AUTHORIZATION, bearer("approved")))
                .andExpect(status().isOk());

        // a run token (here one no run holds) is understood only by TES, and refused there unless its run is active
        String runToken = "Bearer " + RunTokens.mint();
        mockMvc.perform(get("/ga4gh/wes/p1/v1/runs").header(HttpHeaders.AUTHORIZATION, runToken))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/ga4gh/tes/p1/v1/tasks").header(HttpHeaders.AUTHORIZATION, runToken))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/ga4gh/drs/v1/objects/open-object").header(HttpHeaders.AUTHORIZATION, runToken))
                .andExpect(status().isUnauthorized());
    }

    @Test
    public void unknownAndUnhealthyPlatformsAnswerBeforeAuthentication() throws Exception {
        mockMvc.perform(get("/ga4gh/wes/nope/v1/runs"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.msg").value("no compute platform with ID 'nope'"))
                .andExpect(jsonPath("$.status_code").value(404));

        when(connectionChecker.check(any(), any())).thenReturn(List.of("the executor didn't answer"));
        computeHealthService.checkConnections();
        try {
            mockMvc.perform(get("/ga4gh/wes/p1/v1/runs"))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(header().string(HttpHeaders.RETRY_AFTER, "3600"))
                    .andExpect(jsonPath("$.status_code").value(503));
            // service-info reports the health instead
            mockMvc.perform(get("/ga4gh/wes/p1/v1/service-info"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.health.status").value("unhealthy"));
        } finally {
            markConnectionHealthy();
        }
    }
}
