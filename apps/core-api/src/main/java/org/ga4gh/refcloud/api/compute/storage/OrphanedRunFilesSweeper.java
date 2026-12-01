package org.ga4gh.refcloud.api.compute.storage;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;
import lombok.extern.slf4j.Slf4j;
import org.ga4gh.refcloud.api.compute.ComputeConnections;
import org.ga4gh.refcloud.api.compute.ComputeRunConfig;
import org.ga4gh.refcloud.api.compute.run.ComputeRunRepository;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

// deletes the files of runs whose compute_run row is gone (spec 0016): a deleted user's (the admin CLI's user delete
// removes the rows, and can't reach run storage itself), a deleted platform's (its runs go with it), or a submission
// that failed between allocating its directory and inserting its row. only runs unchanged for the grace period: WES
// allocates a run's directory just before inserting its row. a run is kept if any row has its location, so two
// connections sharing storage never delete each other's runs
@Slf4j
@Component
public class OrphanedRunFilesSweeper {

    private final ComputeConnections computeConnections;

    private final RunStorages runStorages;

    private final ComputeRunRepository computeRunRepository;

    private final ComputeRunConfig runConfig;

    public OrphanedRunFilesSweeper(
            ComputeConnections computeConnections,
            RunStorages runStorages,
            ComputeRunRepository computeRunRepository,
            ComputeRunConfig runConfig) {
        this.computeConnections = computeConnections;
        this.runStorages = runStorages;
        this.computeRunRepository = computeRunRepository;
        this.runConfig = runConfig;
    }

    @Scheduled(
            initialDelayString = "${ga4gh.refcloud.compute.runs.orphan-sweep-interval}",
            fixedDelayString = "${ga4gh.refcloud.compute.runs.orphan-sweep-interval}")
    public void sweep() {
        List<RunStorage> storages = new ArrayList<>();
        for (String connectionKey : computeConnections.keys()) {
            try {
                storages.add(runStorages.forConnection(connectionKey));
            } catch (RuntimeException exception) {
                log.warn("could not sweep connection {}'s run storage: {}", connectionKey, exception.toString());
            }
        }
        sweep(
                storages,
                computeRunRepository::existsByRunDirectory,
                Instant.now().minus(runConfig.orphanGracePeriod()));
    }

    // deletes, in each storage, the runs no row knows that haven't changed since the cutoff, and returns their
    // locations. a storage that can't be listed, or a run that can't be deleted, is logged and skipped
    static List<String> sweep(List<RunStorage> storages, Predicate<String> hasRow, Instant unchangedSince) {
        List<String> deleted = new ArrayList<>();
        for (RunStorage storage : storages) {
            List<StoredRun> runs;
            try {
                runs = storage.listRuns();
            } catch (Exception exception) {
                log.warn("could not list a {} run storage: {}", storage.type(), exception.toString());
                continue;
            }
            for (StoredRun run : runs) {
                if (run.lastModified().isAfter(unchangedSince) || hasRow.test(run.location())) {
                    continue;
                }
                try {
                    storage.deleteRun(run.location());
                    deleted.add(run.location());
                    log.info("deleted the files of {}, which no run has any more", run.location());
                } catch (Exception exception) {
                    // e.g. root-owned task files on a shared filesystem in native mode on linux, as removeIntermediates
                    log.warn("could not fully delete {}: {}", run.location(), exception.toString());
                }
            }
        }
        return deleted;
    }
}
