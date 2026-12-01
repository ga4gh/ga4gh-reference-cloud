import { describe, expect, it } from "vitest";

import {
  formatDuration,
  formatSize,
  isCancellable,
  isFinished,
  lastLines,
  mergeRuns,
  outputDownloadPath,
  type PlatformRuns,
  type RunSummary,
  shortRunId,
  stateLabel,
  statePillClass,
} from "./workflowRuns";

const run = (run_id: string, submitted_time?: string, state = "COMPLETE"): RunSummary => ({
  run_id,
  state,
  tags: {},
  submitted_time,
});

const ids = (runs: { run_id: string; platformId: string }[]) => runs.map((r) => `${r.platformId}/${r.run_id}`);

describe("states", () => {
  it("knows which states are finished and which can be cancelled", () => {
    for (const state of ["COMPLETE", "EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED", "PREEMPTED"]) {
      expect(isFinished(state)).toBe(true);
      expect(isCancellable(state)).toBe(false);
    }
    for (const state of ["QUEUED", "INITIALIZING", "RUNNING", "PAUSED"]) {
      expect(isFinished(state)).toBe(false);
      expect(isCancellable(state)).toBe(true);
    }
    // cancelling: not finished yet, and already being cancelled
    expect(isFinished("CANCELING")).toBe(false);
    expect(isCancellable("CANCELING")).toBe(false);
  });

  it("labels and colours each state, and falls back for unknown ones", () => {
    expect(stateLabel("EXECUTOR_ERROR")).toBe("Executor error");
    expect(stateLabel("CANCELED")).toBe("Cancelled");
    expect(statePillClass("COMPLETE")).toBe("ga4gh-status ga4gh-status--approved");
    expect(statePillClass("SYSTEM_ERROR")).toBe("ga4gh-status ga4gh-status--denied");
    expect(stateLabel("SOMETHING_NEW")).toBe("SOMETHING_NEW");
    expect(statePillClass("SOMETHING_NEW")).toBe("ga4gh-status ga4gh-status--not-requested");
  });
});

describe("mergeRuns", () => {
  it("merges platforms newest first", () => {
    const merged = mergeRuns({
      a: { runs: [run("a2", "2026-11-26T10:00:03Z"), run("a1", "2026-11-26T10:00:01Z")], nextPageToken: "" },
      b: { runs: [run("b1", "2026-11-26T10:00:02Z")], nextPageToken: "" },
    });
    expect(ids(merged.runs)).toEqual(["a/a2", "b/b1", "a/a1"]);
    expect(merged.hasMore).toBe(false);
  });

  it("compares times, not strings, since fractional seconds vary in length", () => {
    // as strings, "10:00:01.5Z" sorts before "10:00:01Z" ("." < "Z"), though it's later
    const merged = mergeRuns({
      a: { runs: [run("later", "2026-11-26T10:00:01.5Z")], nextPageToken: "" },
      b: { runs: [run("earlier", "2026-11-26T10:00:01Z")], nextPageToken: "" },
    });
    expect(ids(merged.runs)).toEqual(["a/later", "b/earlier"]);
  });

  it("orders runs submitted at the same time by run ID, as each platform does", () => {
    const merged = mergeRuns({
      a: { runs: [run("r1", "2026-11-26T10:00:00Z")], nextPageToken: "" },
      b: { runs: [run("r2", "2026-11-26T10:00:00Z")], nextPageToken: "" },
    });
    expect(ids(merged.runs)).toEqual(["b/r2", "a/r1"]);
  });

  it("holds back runs older than a platform's unloaded pages", () => {
    // platform a has more pages: its unloaded runs are older than a2, but could be newer than b1
    const byPlatform: Record<string, PlatformRuns> = {
      a: { runs: [run("a3", "2026-11-26T10:00:05Z"), run("a2", "2026-11-26T10:00:03Z")], nextPageToken: "t1" },
      b: { runs: [run("b2", "2026-11-26T10:00:04Z"), run("b1", "2026-11-26T10:00:01Z")], nextPageToken: "" },
    };
    const merged = mergeRuns(byPlatform);
    expect(ids(merged.runs)).toEqual(["a/a3", "b/b2", "a/a2"]);
    expect(merged.hasMore).toBe(true);
  });

  it("uses the newest limit when several platforms have more", () => {
    const merged = mergeRuns({
      a: { runs: [run("a1", "2026-11-26T10:00:05Z")], nextPageToken: "t" },
      b: { runs: [run("b2", "2026-11-26T10:00:04Z"), run("b1", "2026-11-26T10:00:02Z")], nextPageToken: "t" },
    });
    // a's next page could hold anything older than 10:00:05, so nothing older is shown yet
    expect(ids(merged.runs)).toEqual(["a/a1"]);
  });

  it("ignores a failed platform's paging", () => {
    const merged = mergeRuns({
      a: { runs: [], nextPageToken: "t", error: "it answered 503" },
      b: { runs: [run("b1", "2026-11-26T10:00:01Z")], nextPageToken: "" },
    });
    expect(ids(merged.runs)).toEqual(["b/b1"]);
    expect(merged.hasMore).toBe(false);
  });

  it("puts runs without a submission time last", () => {
    const merged = mergeRuns({ a: { runs: [run("old"), run("new", "2026-11-26T10:00:00Z")], nextPageToken: "" } });
    expect(ids(merged.runs)).toEqual(["a/new", "a/old"]);
  });
});

describe("formatting", () => {
  it("shortens run IDs to their first part", () => {
    expect(shortRunId("4f8c2a1e-9b7d-4c3e-8a1f-2b3c4d5e6f70")).toBe("4f8c2a1e");
  });

  it("formats durations", () => {
    const start = "2026-11-26T10:00:00Z";
    expect(formatDuration(start, new Date("2026-11-26T10:00:45Z"))).toBe("45s");
    expect(formatDuration(start, new Date("2026-11-26T10:03:12Z"))).toBe("3m 12s");
    expect(formatDuration(start, new Date("2026-11-26T11:02:59Z"))).toBe("1h 2m");
    // a clock a little behind the server's never shows a negative duration
    expect(formatDuration(start, new Date("2026-11-26T09:59:58Z"))).toBe("0s");
  });

  it("formats sizes in powers of 1000", () => {
    expect(formatSize(0)).toBe("0 B");
    expect(formatSize(999)).toBe("999 B");
    expect(formatSize(1000)).toBe("1.0 kB");
    expect(formatSize(9940)).toBe("9.9 kB");
    expect(formatSize(123_456)).toBe("123 kB");
    expect(formatSize(5_300_000)).toBe("5.3 MB");
    expect(formatSize(2_000_000_000_000_000)).toBe("2000 TB");
  });

  it("rounds into the next unit, not past the unit's end", () => {
    // these used to show as "10.0 kB", "1000 kB" and "1000 MB" (spec 0016, Task 2)
    expect(formatSize(9960)).toBe("10 kB");
    expect(formatSize(999_600)).toBe("1.0 MB");
    expect(formatSize(999_999_999)).toBe("1.0 GB");
  });

  it("links an output through this app's proxy, one encoded segment per path level", () => {
    expect(outputDownloadPath("nextflow-demo", "r1", "reports/checksum report.json")).toBe(
      "/api/ga4gh/wes/nextflow-demo/v1/runs/r1/outputs/reports/checksum%20report.json",
    );
    expect(outputDownloadPath("p", "r", "a#b?c")).toBe("/api/ga4gh/wes/p/v1/runs/r/outputs/a%23b%3Fc");
  });
});

describe("lastLines", () => {
  it("keeps the last lines and counts them all", () => {
    expect(lastLines("1\n2\n3\n4\n", 2)).toEqual({ shown: "3\n4", total: 4, truncated: true });
    expect(lastLines("1\n2", 5)).toEqual({ shown: "1\n2", total: 2, truncated: false });
  });

  it("treats a final line break as the end of the last line", () => {
    expect(lastLines("only\n", 5).total).toBe(1);
  });

  it("counts no lines in an empty text", () => {
    expect(lastLines("", 5)).toEqual({ shown: "", total: 0, truncated: false });
  });
});
