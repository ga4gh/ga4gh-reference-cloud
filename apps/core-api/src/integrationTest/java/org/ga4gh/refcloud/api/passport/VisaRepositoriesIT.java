package org.ga4gh.refcloud.api.passport;

import static org.testng.Assert.assertEquals;
import static org.testng.Assert.assertNull;
import static org.testng.Assert.expectThrows;

import java.util.List;
import org.ga4gh.refcloud.api.core.dataset.DatasetRepository;
import org.ga4gh.refcloud.api.dataconnect.table.DataConnectTable;
import org.ga4gh.refcloud.api.dataconnect.table.DataConnectTableRepository;
import org.ga4gh.refcloud.api.testsupport.RepositoryIntegrationTest;
import org.ga4gh.refcloud.api.testsupport.TestRows;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DataIntegrityViolationException;
import org.testng.annotations.Test;

// visas gate a dataset or a compute platform, never both (spec 0008, D7): the queries that read dataset visas must
// ignore compute platform visas, and the schema refuses a visa that gates neither or both
public class VisaRepositoriesIT extends RepositoryIntegrationTest {

    @Autowired
    private DataConnectTableRepository tables;

    @Autowired
    private DatasetRepository datasets;

    private static List<String> names(List<DataConnectTable> found) {
        return found.stream().map(DataConnectTable::getTableName).toList();
    }

    private void tablesAndAccess() {
        rows.dataset("open");
        rows.dataset("gated");
        rows.datasetVisa("ga4gh_visa:gated", "gated");
        rows.platform("p1", true);
        rows.dataConnectTable("refcloud.platform_wide", null);
        rows.dataConnectTable("refcloud.open.items", "open");
        rows.dataConnectTable("refcloud.gated.items", "gated");
        rows.access("approved", "ga4gh_visa:gated", "Approved");
        rows.access("revoked", "ga4gh_visa:gated", "Revoked");
        // approved for the compute platform only: no dataset access follows from it
        rows.access("computeOnly", TestRows.platformVisa("p1"), "Approved");
    }

    @Test
    public void dataConnectTablesAreVisibleOnlyWithTheDatasetsVisa() {
        tablesAndAccess();
        List<String> openTables = List.of("refcloud.open.items", "refcloud.platform_wide");

        assertEquals(names(tables.findAllVisibleToUser(null)), openTables);
        assertEquals(names(tables.findAllVisibleToUser("revoked")), openTables);
        assertEquals(names(tables.findAllVisibleToUser("computeOnly")), openTables);
        assertEquals(
                names(tables.findAllVisibleToUser("approved")),
                List.of("refcloud.gated.items", "refcloud.open.items", "refcloud.platform_wide"));

        assertEquals(tables.findVisibleByTableName("refcloud.gated.items", null), java.util.Optional.empty());
        assertEquals(
                tables.findVisibleByTableName("refcloud.gated.items", "approved")
                        .map(DataConnectTable::getTableName)
                        .orElseThrow(),
                "refcloud.gated.items");
        assertEquals(names(tables.findAllVisibleToUserByDatasetId("gated", "computeOnly")), List.of());
        assertEquals(
                names(tables.findAllVisibleToUserByDatasetId("gated", "approved")), List.of("refcloud.gated.items"));
    }

    @Test
    public void aDatasetsVisaIsItsOwn() {
        tablesAndAccess();
        assertEquals(
                datasets.findByIdWithTagsAndVisas("gated")
                        .orElseThrow()
                        .getPassportVisa()
                        .getId(),
                "ga4gh_visa:gated");
        assertNull(datasets.findByIdWithTagsAndVisas("open").orElseThrow().getPassportVisa());
        // the compute platform's visa has no dataset, so it's no dataset's
        assertEquals(datasets.findAllWithTagsAndVisas().size(), 2);
    }

    // one statement that fails per test: Postgres aborts the rest of the transaction after an error
    @Test
    public void aVisaMustGateSomething() {
        expectThrows(
                DataIntegrityViolationException.class,
                () -> jdbcTemplate.update(
                        "INSERT INTO passport_visa (id, name, description) VALUES ('v', 'v', 'gates nothing')"));
    }

    @Test
    public void aVisaCantGateBothADatasetAndAPlatform() {
        rows.dataset("d1");
        rows.platform("p1", true);
        expectThrows(DataIntegrityViolationException.class, () -> jdbcTemplate.update("""
                        INSERT INTO passport_visa (id, name, description, dataset_id, compute_platform_id)
                        VALUES ('v', 'v', 'gates both', 'd1', 'p1')
                        """));
    }
}
