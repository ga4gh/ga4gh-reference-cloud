package org.ga4gh.refcloud.api.testsupport;

import java.nio.file.Path;
import org.ga4gh.refcloud.api.compute.engine.HostProcessRunner;
import org.ga4gh.refcloud.api.compute.health.ComputeHealthService;
import org.ga4gh.refcloud.api.compute.health.ConnectionChecker;
import org.ga4gh.refcloud.api.compute.wes.RunPreparationService;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.testng.AbstractTestNGSpringContextTests;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testng.annotations.BeforeClass;

// the whole application (every security chain, filter, controller and service) against the test database, called
// through MockMvc with passports signed by the test JWKS. what isn't real:
//   * the compute connection is the test one (TestConnections), whose health check is mocked to pass;
//   * runs are never prepared or started: run preparation and the host process runner are mocks, so no engine,
//     download or workflow copy ever runs;
//   * the schedulers wait an hour, so none runs again after startup (each test class resets its rows)
// every subclass shares one application context (Spring caches it), so they must not add their own mocks or properties
@SpringBootTest(
        properties = {
            "spring.jpa.hibernate.ddl-auto=validate",
            "spring.jpa.show-sql=false",
            "ga4gh.refcloud.compute.health.check-interval=1h",
            "ga4gh.refcloud.compute.tasks.reconcile-interval=1h",
            "ga4gh.refcloud.compute.runs.poll-interval=1h",
            "ga4gh.refcloud.compute.runs.orphan-sweep-interval=1h",
            "ga4gh.refcloud.compute.wes.preparation-sweep-interval=1h"
        })
@AutoConfigureMockMvc
public abstract class ApplicationIntegrationTest extends AbstractTestNGSpringContextTests {

    // the test connection's storage, before the application context (which reads the file) starts
    protected static final Path STORAGE_ROOT = TestConnections.write();

    @MockitoBean
    protected ConnectionChecker connectionChecker;

    @MockitoBean
    protected RunPreparationService runPreparationService;

    @MockitoBean
    protected HostProcessRunner hostProcessRunner;

    @Autowired
    protected MockMvc mockMvc;

    @Autowired
    protected JdbcTemplate jdbc;

    @Autowired
    protected ComputeHealthService computeHealthService;

    protected TestRows rows;

    @DynamicPropertySource
    static void testServices(DynamicPropertyRegistry registry) {
        PostgreSQLContainer postgres = TestDatabase.start();
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", () -> TestDatabase.USERNAME);
        registry.add("spring.datasource.password", () -> TestDatabase.PASSWORD);
        registry.add("ga4gh.refcloud.data-connect.datasource.url", postgres::getJdbcUrl);
        registry.add("ga4gh.refcloud.data-connect.datasource.username", () -> TestDatabase.READER_USERNAME);
        registry.add("ga4gh.refcloud.data-connect.datasource.password", () -> TestDatabase.READER_PASSWORD);
        registry.add("spring.security.oauth2.resourceserver.jwt.jwk-set-uri", TestJwks::jwkSetUri);
    }

    // runs after the superclass's @BeforeClass, which starts (or reuses) the context and injects the fields
    @BeforeClass(alwaysRun = true)
    protected void resetRowsAndHealth() {
        rows = new TestRows(jdbc);
        rows.reset();
        markConnectionHealthy();
    }

    // the health check, run now with the (mocked) checker's current answer; a platform is unavailable until checked
    protected void markConnectionHealthy() {
        Mockito.reset(connectionChecker);
        computeHealthService.checkConnections();
    }

    // passport headers
    protected static String bearer(String userId) {
        return "Bearer " + TestJwks.token(userId);
    }
}
