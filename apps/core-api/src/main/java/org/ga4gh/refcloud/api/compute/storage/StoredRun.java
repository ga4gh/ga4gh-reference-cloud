package org.ga4gh.refcloud.api.compute.storage;

import java.time.Instant;

// a run a storage holds files for: its location (as allocate returned it, so it compares with
// compute_run.run_directory), and when anything in it last changed
public record StoredRun(String location, Instant lastModified) {}
