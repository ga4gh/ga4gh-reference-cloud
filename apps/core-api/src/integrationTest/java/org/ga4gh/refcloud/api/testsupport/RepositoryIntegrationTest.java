package org.ga4gh.refcloud.api.testsupport;

import org.ga4gh.refcloud.api.utils.HibernateJackson3BridgeConfig;
import org.springframework.boot.autoconfigure.ImportAutoConfiguration;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;
import org.springframework.boot.jackson.autoconfigure.JacksonAutoConfiguration;
import org.springframework.boot.jdbc.test.autoconfigure.AutoConfigureTestDatabase;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.testng.AbstractTransactionalTestNGSpringContextTests;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testng.annotations.BeforeMethod;

// the repositories (a JPA slice: entities, repositories, the JSON mapping) against the test database. every test
// method runs in a transaction that's rolled back, so the rows it writes (with SQL, through rows) never outlive it.
// Hibernate validates every entity against the migrated schema when the slice starts
@DataJpaTest(properties = "spring.jpa.hibernate.ddl-auto=validate", showSql = false)
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@ImportAutoConfiguration(JacksonAutoConfiguration.class)
@Import(HibernateJackson3BridgeConfig.class)
public abstract class RepositoryIntegrationTest extends AbstractTransactionalTestNGSpringContextTests {

    protected TestRows rows;

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry registry) {
        PostgreSQLContainer postgres = TestDatabase.start();
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", () -> TestDatabase.USERNAME);
        registry.add("spring.datasource.password", () -> TestDatabase.PASSWORD);
    }

    // inside the test method's transaction (the superclass's @BeforeMethod starts it first). the application tests
    // commit their rows, so this starts from none
    @BeforeMethod(alwaysRun = true)
    protected void emptyTables() {
        rows = new TestRows(jdbcTemplate);
        rows.reset();
    }
}
