// The first journey (spec 0016, Task 4): a new researcher registers, requests access to 1000 Genomes, and once the
// admin approves it, reads one of its DRS objects with their passport. The test users are deleted before (leftovers
// from an interrupted run) and after, even when a step fails.

import { expect, test } from "@playwright/test";

import { deleteTestUser, setVisaRequest } from "../src/admin";
import { loadConfig } from "../src/config";
import { drsObject, GENOMES } from "../src/ga4gh";
import { passport, register, requestDatasetAccess, expectDatasetStatus, subject } from "../src/researcher";

const config = loadConfig();
const researcher = { email: config.email, password: config.password, firstName: "Journey", lastName: "Researcher" };

test.describe.configure({ mode: "serial" });

test.beforeAll(async () => {
  for (const email of [config.email, config.deniedEmail]) {
    await deleteTestUser(config, email);
  }
});

test.afterAll(async () => {
  for (const email of [config.email, config.deniedEmail]) {
    await deleteTestUser(config, email);
    // and nothing is left: a second delete finds no user
    const again = await deleteTestUser(config, email);
    expect(again.output).toContain("nothing to delete");
  }
});

test("a researcher gets access to 1000 Genomes and reads it with their passport", async ({ page, request }) => {
  await test.step("registers", async () => {
    await register(page, researcher);
  });

  await test.step("requests access to 1000 Genomes", async () => {
    await requestDatasetAccess(page, GENOMES.name);
  });

  const token = await test.step("copies their passport", async () => passport(page));

  const userId = subject(token);

  await test.step("can't read 1000 Genomes yet", async () => {
    const response = await drsObject(request, GENOMES.drsObject, token);
    expect(response.status()).toBe(403);
  });

  await test.step("the admin approves the request", async () => {
    await setVisaRequest(config, "approve", userId, GENOMES.visaId);
  });

  await test.step("sees Approved on Browse Datasets", async () => {
    await expectDatasetStatus(page, GENOMES.name, "Approved");
  });

  await test.step("reads a 1000 Genomes object with the same passport", async () => {
    // access is checked against the refcloud's database on every request, so the passport needs no refresh
    const response = await drsObject(request, GENOMES.drsObject, token);
    expect(response.status()).toBe(200);
    const object = (await response.json()) as { id: string; checksums: unknown[] };
    expect(object.id).toBe(GENOMES.drsObject);
    expect(object.checksums.length).toBeGreaterThan(0);
  });
});
