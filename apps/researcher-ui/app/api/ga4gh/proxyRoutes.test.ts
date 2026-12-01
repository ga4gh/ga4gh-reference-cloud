// The WES and TES proxy routes (spec 0014), through their handlers to a stand-in core-api: which paths and query
// parameters reach core-api, and which requests are refused before they get there
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "access_token" ? { value: "passport-token" } : undefined) }),
}));

import { POST as cancelRun } from "./wes/[platformId]/v1/runs/[runId]/cancel/route";
import { GET as runLogs } from "./wes/[platformId]/v1/runs/[runId]/logs/[stream]/route";
import { GET as runOutput } from "./wes/[platformId]/v1/runs/[runId]/outputs/[...path]/route";
import { GET as listRuns } from "./wes/[platformId]/v1/runs/route";
import { GET as getTask } from "./tes/[platformId]/v1/tasks/[id]/route";

const CORE_API = "http://core-api.test:8080";
let fetchMock: ReturnType<typeof vi.fn>;

const request = (url: string, method = "GET") => new NextRequest(`https://refcloud.test${url}`, { method });
const context = <T>(params: T) => ({ params: Promise.resolve(params) });
// the URL core-api was asked for, and with which method
const forwarded = () => ({ url: String(fetchMock.mock.calls[0][0]), method: fetchMock.mock.calls[0][1]?.method });

beforeEach(() => {
  vi.stubEnv("REFCLOUD_API_BASE_URL", CORE_API);
  fetchMock = vi.fn(async () => new Response("{}", { headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("WES runs list", () => {
  it("passes only the paging parameters", async () => {
    await listRuns(
      request("/api/ga4gh/wes/p1/v1/runs?page_size=20&page_token=abc&state=RUNNING"),
      context({ platformId: "p1" }),
    );
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs?page_size=20&page_token=abc`);
  });

  it("refuses a platform ID that would leave the path", async () => {
    const response = await listRuns(request("/x"), context({ platformId: ".." }));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("WES cancel", () => {
  it("POSTs to the run's cancel endpoint", async () => {
    await cancelRun(request("/x", "POST"), context({ platformId: "p1", runId: "r1" }));
    expect(forwarded()).toEqual({ url: `${CORE_API}/ga4gh/wes/p1/v1/runs/r1/cancel`, method: "POST" });
  });

  it("encodes a run ID into one segment", async () => {
    await cancelRun(request("/x", "POST"), context({ platformId: "p1", runId: "r1/../../other" }));
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs/r1%2F..%2F..%2Fother/cancel`);
  });
});

describe("WES logs", () => {
  it("forwards stdout and stderr", async () => {
    await runLogs(request("/x"), context({ platformId: "p1", runId: "r1", stream: "stderr" }));
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs/r1/logs/stderr`);
  });

  it("refuses any other stream", async () => {
    const response = await runLogs(request("/x"), context({ platformId: "p1", runId: "r1", stream: "secrets" }));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("saves the log as <run id>-<stream>.log with download=1", async () => {
    const response = await runLogs(
      request("/x?download=1"),
      context({ platformId: "p1", runId: "r1", stream: "stdout" }),
    );
    expect(response.headers.get("Content-Disposition")).toBe('attachment; filename="r1-stdout.log"');
  });
});

describe("WES outputs", () => {
  it("forwards each path level as its own encoded segment", async () => {
    await runOutput(
      request("/x"),
      context({ platformId: "p1", runId: "r1", path: ["reports", "checksum report.json"] }),
    );
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs/r1/outputs/reports/checksum%20report.json`);
  });

  it.each([[["..", "work", "secret"]], [["a", ".", "b"]], [[]]])("refuses the path %j", async (path) => {
    const response = await runOutput(request("/x"), context({ platformId: "p1", runId: "r1", path }));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("TES task", () => {
  it.each(["MINIMAL", "BASIC", "FULL"])("passes the %s view", async (view) => {
    await getTask(request(`/x?view=${view}`), context({ platformId: "p1", id: "t1" }));
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/tes/p1/v1/tasks/t1?view=${view}`);
  });

  it("asks without a view when none is given", async () => {
    await getTask(request("/x"), context({ platformId: "p1", id: "t1" }));
    expect(forwarded().url).toBe(`${CORE_API}/ga4gh/tes/p1/v1/tasks/t1`);
  });

  it("refuses an unknown view", async () => {
    const response = await getTask(request("/x?view=EVERYTHING"), context({ platformId: "p1", id: "t1" }));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
