import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// the passport cookie, as next/headers would read it from the request
const cookieJar = vi.hoisted(() => ({ accessToken: undefined as string | undefined }));
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) =>
      name === "access_token" && cookieJar.accessToken ? { value: cookieJar.accessToken } : undefined,
  }),
}));

import { encodeSegments, forwardToCoreApi, invalidPath } from "./ga4ghProxy";

const CORE_API = "http://core-api.test:8080";

function coreApiAnswers(response: Response) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    void input;
    void init;
    return response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => {
  vi.stubEnv("REFCLOUD_API_BASE_URL", CORE_API);
  cookieJar.accessToken = "passport-token";
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("forwardToCoreApi", () => {
  it("forwards with the researcher's passport, and passes core-api's answer through", async () => {
    const fetchMock = coreApiAnswers(Response.json({ runs: [], next_page_token: "" }, { status: 200 }));

    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs", { label: "test" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs`);
    expect(init?.headers).toEqual({ Authorization: "Bearer passport-token" });
    expect(init?.method).toBe("GET");
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual({ runs: [], next_page_token: "" });
  });

  it("forwards anonymously without the cookie", async () => {
    cookieJar.accessToken = undefined;
    const fetchMock = coreApiAnswers(Response.json({ msg: "unauthorized" }, { status: 401 }));

    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs", { label: "test" });

    expect(fetchMock.mock.calls[0][1]?.headers).toEqual({});
    expect(response.status).toBe(401);
  });

  it("passes only the query parameters that have a value", async () => {
    const fetchMock = coreApiAnswers(Response.json({}));
    await forwardToCoreApi("/ga4gh/wes/p1/v1/runs", { query: { page_size: "20", page_token: null }, label: "test" });
    expect(String(fetchMock.mock.calls[0][0])).toBe(`${CORE_API}/ga4gh/wes/p1/v1/runs?page_size=20`);
  });

  it("passes error statuses and bodies through unchanged", async () => {
    coreApiAnswers(Response.json({ msg: "run not found", status_code: 404 }, { status: 404 }));
    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs/r1", { label: "test" });
    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ msg: "run not found", status_code: 404 });
  });

  it("answers 502 when core-api can't be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs", { label: "test" });
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ message: "Gateway Failure" });
  });

  it("answers 500 when it isn't configured", async () => {
    vi.stubEnv("REFCLOUD_API_BASE_URL", "");
    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs", { label: "test" });
    expect(response.status).toBe(500);
  });

  it("sends a POST when asked", async () => {
    const fetchMock = coreApiAnswers(Response.json({ run_id: "r1" }));
    await forwardToCoreApi("/ga4gh/wes/p1/v1/runs/r1/cancel", { method: "POST", label: "test" });
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
  });

  it("streams a body with core-api's type and file name", async () => {
    coreApiAnswers(
      new Response("line 1\nline 2\n", {
        headers: { "Content-Type": "text/plain", "Content-Disposition": 'attachment; filename="report.json"' },
      }),
    );
    const response = await forwardToCoreApi("/ga4gh/wes/p1/v1/runs/r1/outputs/report.json", {
      stream: true,
      label: "test",
    });
    expect(response.headers.get("Content-Type")).toBe("text/plain");
    expect(response.headers.get("Content-Disposition")).toBe('attachment; filename="report.json"');
    expect(await response.text()).toBe("line 1\nline 2\n");
  });

  it("saves a streamed body under a safe file name", async () => {
    coreApiAnswers(new Response("log"));
    const response = await forwardToCoreApi("/x", { stream: true, download: 'r1"\r\n\\-stdout.log', label: "test" });
    expect(response.headers.get("Content-Disposition")).toBe('attachment; filename="r1____-stdout.log"');
    expect(response.headers.get("Content-Type")).toBe("text/plain;charset=UTF-8");
  });

  it("parses an error instead of streaming it", async () => {
    coreApiAnswers(Response.json({ msg: "no such output" }, { status: 404 }));
    const response = await forwardToCoreApi("/x", { stream: true, label: "test" });
    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ msg: "no such output" });
  });
});

describe("encodeSegments", () => {
  it("encodes each segment, so none can add path levels", () => {
    expect(encodeSegments("p1", "v1", "runs", "a/b?c#d")).toBe("p1/v1/runs/a%2Fb%3Fc%23d");
  });

  it.each([[""], ["."], [".."]])("refuses %j, which a URL would resolve away", (segment) => {
    expect(encodeSegments("p1", segment, "runs")).toBeNull();
  });

  it("answers 400 for a refused path", async () => {
    const response = invalidPath();
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ message: "Invalid path" });
  });
});
