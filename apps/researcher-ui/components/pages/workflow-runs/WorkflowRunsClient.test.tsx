// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ComputePlatform } from "@/components/pages/compute-platforms/ComputePlatformsClient";
import { PassportVisaAssertionStatus } from "@/utils/passportVisa";
import type { RunListResponse, RunSummary } from "@/utils/workflowRuns";

// the page's surroundings, which need a session, a router and the app's settings
vi.mock("@/components/layout/AppLayout", () => ({
  default: ({ children }: { children: ReactNode }) => <>{children}</>,
}));
vi.mock("@/components/context/EnvContext", () => ({
  useEnv: () => ({ REFCLOUD_DOCS_URL: "https://docs.refcloud.test" }),
}));
vi.mock("@/components/context/PassportTokenContext", () => ({ usePassportToken: () => ({ isTokenLoaded: true }) }));
vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: ReactNode }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

import WorkflowRunsClient from "./WorkflowRunsClient";

const DRS_CHECKSUM = "refcloud:bundled/drs-checksum";

function platform(id: string, name: string, status: PassportVisaAssertionStatus): ComputePlatform {
  return {
    id,
    name,
    description: "",
    platformType: "nextflow-funnel-kubernetes",
    health: { status: "healthy" },
    wesUrl: `https://refcloud.test/ga4gh/wes/${id}/v1`,
    tesUrl: `https://refcloud.test/ga4gh/tes/${id}/v1`,
    limits: {
      maxConcurrentRuns: 1,
      maxTaskCpuCores: 1,
      maxTaskMemoryGb: 1,
      maxTaskDiskGb: 1,
      maxRunDurationSeconds: 600,
      monthlyCoreHours: null,
    },
    workflows: [
      {
        name: "DRS checksum",
        description: "",
        workflowUrl: DRS_CHECKSUM,
        workflowType: "NFL",
        workflowTypeVersion: "DSL2",
      },
    ],
    visa: {
      id: `ga4gh_visa:compute_platform:${id}`,
      name: name,
      description: "",
      assertion: { userId: "u1", currentStatus: status, currentStatusAt: "2026-11-26T10:00:00Z" },
    },
  };
}

const LOCAL = platform("local", "Local Demo", PassportVisaAssertionStatus.Approved);
const AWS = platform("aws", "Nextflow on AWS", PassportVisaAssertionStatus.Approved);
const PENDING = platform("pending", "Not Yet Approved", PassportVisaAssertionStatus.Requested);

const run = (run_id: string, submitted_time: string, workflow_url = DRS_CHECKSUM): RunSummary => ({
  run_id,
  state: "COMPLETE",
  tags: {},
  workflow_url,
  submitted_time,
  start_time: submitted_time,
  end_time: submitted_time,
});

// a stand-in for the UI's WES proxy: each platform's pages, by page token ("" for the first page)
function wes(pages: Record<string, Record<string, RunListResponse | number>>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input), "https://refcloud.test");
    const platformId = decodeURIComponent(url.pathname.split("/")[4]);
    const page = pages[platformId]?.[url.searchParams.get("page_token") ?? ""];
    if (page === undefined) throw new TypeError("fetch failed");
    return typeof page === "number" ? new Response("{}", { status: page }) : Response.json(page);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const askedPlatforms = (fetchMock: ReturnType<typeof vi.fn>) =>
  fetchMock.mock.calls.map(([input]) => new URL(String(input), "https://refcloud.test").pathname.split("/")[4]);

const rows = () => within(screen.getByRole("table")).getAllByRole("row").slice(1);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("WorkflowRunsClient", () => {
  it("lists the runs from every approved platform, newest first", async () => {
    const fetchMock = wes({
      local: {
        "": {
          runs: [run("1111-a", "2026-11-26T10:00:03Z"), run("1111-b", "2026-11-26T10:00:01Z")],
          next_page_token: "",
        },
      },
      aws: {
        "": {
          runs: [run("2222-a", "2026-11-26T10:00:02Z", "https://github.com/x/y/blob/sha/main.nf")],
          next_page_token: "",
        },
      },
    });

    render(<WorkflowRunsClient initialPlatforms={[LOCAL, AWS, PENDING]} />);

    expect(await screen.findByRole("table")).toBeTruthy();
    const cells = rows().map((row) =>
      within(row)
        .getAllByRole("cell")
        .slice(0, 4)
        .map((cell) => cell.textContent),
    );
    expect(cells).toEqual([
      ["1111", "DRS checksum", "Local Demo", "Complete"],
      // a workflow that isn't on the platform's allowlist (any more) shows its URL
      ["2222", "https://github.com/x/y/blob/sha/main.nf", "Nextflow on AWS", "Complete"],
      ["1111", "DRS checksum", "Local Demo", "Complete"],
    ]);
    // each run links to its page
    expect(within(rows()[0]).getByRole("link").getAttribute("href")).toBe("/workflow-runs/local/1111-a");
    // WES refuses platforms without an approved visa, so they're never asked
    expect(askedPlatforms(fetchMock).sort()).toEqual(["aws", "local"]);
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });

  it("asks each platform for 20 runs at a time", async () => {
    const fetchMock = wes({ local: { "": { runs: [], next_page_token: "" } } });
    render(<WorkflowRunsClient initialPlatforms={[LOCAL]} />);
    await screen.findByText(/haven't submitted any workflow runs/);
    expect(String(fetchMock.mock.calls[0][0])).toBe("/api/ga4gh/wes/local/v1/runs?page_size=20");
  });

  it("loads more from the platforms that have more", async () => {
    const fetchMock = wes({
      local: {
        "": { runs: [run("1111-new", "2026-11-26T10:00:05Z")], next_page_token: "t1" },
        t1: { runs: [run("1111-old", "2026-11-26T10:00:01Z")], next_page_token: "" },
      },
      aws: { "": { runs: [run("2222-mid", "2026-11-26T10:00:03Z")], next_page_token: "" } },
    });

    render(<WorkflowRunsClient initialPlatforms={[LOCAL, AWS]} />);

    // aws's run is older than local's unloaded page could be, so it waits
    await screen.findByRole("table");
    expect(rows().map((row) => within(row).getByRole("link").getAttribute("title"))).toEqual(["1111-new"]);

    await userEvent.click(screen.getByRole("button", { name: "Load more" }));

    await screen.findByTitle("1111-old");
    expect(rows().map((row) => within(row).getByRole("link").getAttribute("title"))).toEqual([
      "1111-new",
      "2222-mid",
      "1111-old",
    ]);
    expect(String(fetchMock.mock.calls.at(-1)?.[0])).toBe("/api/ga4gh/wes/local/v1/runs?page_size=20&page_token=t1");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });

  it("still lists the other platforms' runs when one fails", async () => {
    wes({
      local: { "": { runs: [run("1111-a", "2026-11-26T10:00:01Z")], next_page_token: "" } },
      aws: { "": 503 },
    });

    render(<WorkflowRunsClient initialPlatforms={[LOCAL, AWS]} />);

    const warning = await screen.findByRole("alert");
    expect(warning.textContent).toBe(
      "Could not load your runs on Nextflow on AWS: it answered 503. Runs on other platforms are listed below.",
    );
    expect(rows()).toHaveLength(1);
  });

  it("says so when a platform can't be reached", async () => {
    wes({ local: {} });
    render(<WorkflowRunsClient initialPlatforms={[LOCAL]} />);
    expect((await screen.findByRole("alert")).textContent).toContain("Local Demo: it couldn't be reached");
  });

  it("points to Browse Compute Platforms without an approved platform", async () => {
    const fetchMock = wes({});
    render(<WorkflowRunsClient initialPlatforms={[PENDING]} />);
    const link = await screen.findByRole("link", { name: "Request access on Browse Compute Platforms" });
    expect(link.getAttribute("href")).toBe("/compute-platforms");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("points to the WES demo when there are no runs yet", async () => {
    wes({ local: { "": { runs: [], next_page_token: "" } } });
    render(<WorkflowRunsClient initialPlatforms={[LOCAL]} />);
    const link = await screen.findByRole("link", { name: "Run a Workflow Via WES" });
    expect(link.getAttribute("href")).toBe("https://docs.refcloud.test/docs/interactive-demos/run-a-workflow-via-wes");
  });

  it("fetches the platforms itself when the server couldn't", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) =>
        String(input) === "/api/compute-platforms"
          ? Response.json([LOCAL])
          : Response.json({ runs: [], next_page_token: "" }),
      ),
    );
    render(<WorkflowRunsClient initialPlatforms={null} />);
    expect(await screen.findByText(/haven't submitted any workflow runs/)).toBeTruthy();
  });

  it("says so when the platforms can't be loaded at all", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("{}", { status: 500 })),
    );
    render(<WorkflowRunsClient initialPlatforms={null} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Could not load the compute platforms. Try again later.",
    );
  });
});
