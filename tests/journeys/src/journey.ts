// What every journey shares: its two test researchers, a browser session for the second one, and the cleanup around
// it: leftovers deleted before it starts, its users deleted after it, even when a step failed, with a check that
// nothing is left. A journey's compute runs are cancelled (and awaited) first, since user delete refuses a user with an
// unfinished run.

import { expect, request as playwrightRequest, test, type Browser, type BrowserContext } from "@playwright/test";

import { deleteTestUser } from "./admin";
import type { Config } from "./config";
import { cancelWesRun, FINISHED_STATES, wesRunState } from "./ga4gh";
import type { Researcher } from "./researcher";

const RUN_END_TIMEOUT_MS = 5 * 60_000;

// the approved researcher, and the second one (the email's plus-address): denied 1000 Genomes in the journeys
export function researchers(config: Config): { approved: Researcher; denied: Researcher } {
  return {
    approved: { email: config.email, password: config.password, firstName: "Journey", lastName: "Researcher" },
    denied: { email: config.deniedEmail, password: config.password, firstName: "Journey", lastName: "Denied" },
  };
}

// a second researcher's own browser session, with the suite's settings (the fixture's context is the first's)
export function newResearcherContext(browser: Browser, config: Config): Promise<BrowserContext> {
  return browser.newContext({ baseURL: config.baseUrl.toString(), ignoreHTTPSErrors: config.ignoreTlsErrors });
}

type TrackedRun = { platformId: string; runId: string; token: string };

// registers the journey's cleanup hooks; returns trackRun, for every run the journey submits
export function cleanUpTestUsers(config: Config): { trackRun: (run: TrackedRun) => void } {
  const runs: TrackedRun[] = [];

  test.beforeAll(async () => {
    for (const email of [config.email, config.deniedEmail]) {
      await deleteTestUser(config, email);
    }
  });

  test.afterAll(async () => {
    await endRuns(config, runs);
    for (const email of [config.email, config.deniedEmail]) {
      await deleteTestUser(config, email);
      // and nothing is left: a second delete finds no user
      const again = await deleteTestUser(config, email);
      expect(again.output).toContain("nothing to delete");
    }
  });

  return { trackRun: (run) => runs.push(run) };
}

// cancels the journey's runs that haven't ended, then waits for them all to end
async function endRuns(config: Config, runs: TrackedRun[]): Promise<void> {
  if (runs.length === 0) {
    return;
  }
  const api = await playwrightRequest.newContext({
    baseURL: config.baseUrl.toString(),
    ignoreHTTPSErrors: config.ignoreTlsErrors,
  });
  try {
    for (const run of runs) {
      if (!FINISHED_STATES.has(await wesRunState(api, run.platformId, run.runId, run.token))) {
        await cancelWesRun(api, run.platformId, run.runId, run.token);
      }
    }
    for (const run of runs) {
      await expect
        .poll(() => wesRunState(api, run.platformId, run.runId, run.token), {
          message: `run ${run.runId} to end before its user is deleted`,
          timeout: RUN_END_TIMEOUT_MS,
          intervals: [5_000],
        })
        .toMatch(/^(COMPLETE|EXECUTOR_ERROR|SYSTEM_ERROR|CANCELED|PREEMPTED)$/);
    }
  } finally {
    await api.dispose();
  }
}
