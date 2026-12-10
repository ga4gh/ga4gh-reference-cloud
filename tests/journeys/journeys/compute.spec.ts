// The compute journey (spec 0016, Task 6): a researcher with access to 1000 Genomes and a compute platform submits the
// bundled drs-checksum workflow through WES, follows it on its run page to the end, and downloads its report, whose
// MD5 must match the one DRS gives for the object. A second run is cancelled from its page. Another researcher, with
// access to the platform but not the dataset, can't see either run or read the object. The platform is the first on
// Browse Compute Platforms that's healthy and allowlists drs-checksum; with none, the journey is skipped, saying why.

import { expect, test } from "@playwright/test";

import { setVisaRequest } from "../src/admin";
import { loadConfig } from "../src/config";
import {
  drsMd5,
  drsObject,
  DRS_CHECKSUM,
  GENOMES,
  submitDrsChecksum,
  wesRun,
  wesRuns,
  wesServiceInfo,
} from "../src/ga4gh";
import { cleanUpTestUsers, newResearcherContext, researchers } from "../src/journey";
import {
  cancelRunFromPage,
  downloadOutput,
  listedRuns,
  openRun,
  passport,
  register,
  requestDatasetAccess,
  requestPlatformAccess,
  subject,
  usablePlatform,
  waitForRunState,
} from "../src/researcher";

const config = loadConfig();
const { approved, denied } = researchers(config);
// a run's input: the deployment's own DRS object
const input = `drs://${config.baseUrl.host}/${GENOMES.drsObject}`;

// the demo runs in about 90 s on AWS; locally the first run may also pull images
const RUN_COMPLETE_TIMEOUT_MS = 10 * 60_000;
const RUN_CANCEL_TIMEOUT_MS = 5 * 60_000;

test.describe.configure({ mode: "serial" });
const { trackRun } = cleanUpTestUsers(config);

test("a researcher runs, follows and cancels workflows; another researcher can't see them", async ({
  page,
  request,
  browser,
}) => {
  test.setTimeout(25 * 60_000);
  const otherContext = await newResearcherContext(browser, config);
  const otherPage = await otherContext.newPage();

  try {
    await test.step("both researchers register", async () => {
      await register(page, approved);
      await register(otherPage, denied);
    });

    const platform = await test.step("a platform offers drs-checksum", async () =>
      usablePlatform(page, DRS_CHECKSUM.workflowUrl));

    // eslint-disable-next-line playwright/no-skipped-test -- decision 10: a deployment without compute reports the journey skipped, saying why
    test.skip(platform === null, "no compute platform offered: none is healthy with drs-checksum allowlisted");
    // eslint-disable-next-line playwright/no-conditional-in-test -- narrows the type: test.skip has already stopped the test
    if (platform === null) return;
    const platformVisa = `ga4gh_visa:compute_platform:${platform.id}`;

    await test.step(`${platform.name}'s WES service-info says it's healthy`, async () => {
      const response = await wesServiceInfo(request, platform.id);
      expect(response.status()).toBe(200);
      expect(((await response.json()) as { health: { status: string } }).health.status).toBe("healthy");
    });

    await test.step("they request access: one to 1000 Genomes and the platform, the other to the platform", async () => {
      await requestDatasetAccess(page, GENOMES.name);
      await requestPlatformAccess(page, platform);
      await requestPlatformAccess(otherPage, platform);
    });

    const token = await test.step("both copy their passports", async () => passport(page));

    const otherToken = await passport(otherPage);

    await test.step("the admin approves the requests", async () => {
      await setVisaRequest(config, "approve", subject(token), GENOMES.visaId);
      await setVisaRequest(config, "approve", subject(token), platformVisa);
      await setVisaRequest(config, "approve", subject(otherToken), platformVisa);
    });

    const runId = await test.step("submits drs-checksum on the 1000 Genomes object through WES", async () => {
      const id = await submitDrsChecksum(request, platform.id, input, token);
      trackRun({ platformId: platform.id, runId: id, token });
      return id;
    });

    await test.step("follows the run on its page until it completes", async () => {
      await openRun(page, platform.id, runId);
      const state = await waitForRunState(
        page,
        ["Complete", "Executor error", "System error", "Cancelled", "Preempted"],
        RUN_COMPLETE_TIMEOUT_MS,
      );
      expect(state, "the run's page shows why it ended in its Reason field").toBe("Complete");
    });

    await test.step("downloads the report from the run's page: its MD5 is DRS's", async () => {
      const report = JSON.parse(await downloadOutput(page, DRS_CHECKSUM.report)) as { md5: string };
      expect(report.md5).toBe(await drsMd5(request, GENOMES.drsObject, token));
    });

    const cancelledId = await test.step("submits a second run and cancels it from its page", async () => {
      const id = await submitDrsChecksum(request, platform.id, input, token);
      trackRun({ platformId: platform.id, runId: id, token });
      await openRun(page, platform.id, id);
      await cancelRunFromPage(page);
      expect(await waitForRunState(page, ["Cancelled"], RUN_CANCEL_TIMEOUT_MS)).toBe("Cancelled");
      return id;
    });

    await test.step("View Workflow Runs lists both", async () => {
      const listed = await listedRuns(page);
      expect(listed).toContain(runId);
      expect(listed).toContain(cancelledId);
    });

    await test.step("the other researcher can't see the runs, or read the object", async () => {
      const runs = await wesRuns(request, platform.id, otherToken);
      expect(runs.status()).toBe(200);
      expect(((await runs.json()) as { runs: unknown[] }).runs).toEqual([]);
      expect((await wesRun(request, platform.id, runId, otherToken)).status()).toBe(404);
      expect((await drsObject(request, GENOMES.drsObject, otherToken)).status()).toBe(403);
    });

    await test.step("WES refuses requests without a passport", async () => {
      expect((await wesRuns(request, platform.id)).status()).toBe(401);
    });
  } finally {
    await otherContext.close();
  }
});
