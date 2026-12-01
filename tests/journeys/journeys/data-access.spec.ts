// The data access journey (spec 0016, Tasks 4 and 6): two new researchers request access to 1000 Genomes; the admin
// approves one and denies the other. Each reads (or is refused) its DRS objects and Data Connect tables with their
// passport; the approved one logs out and back in, then loses access when the admin revokes it. Open data (refget's
// conformance sequences) and the services' descriptions need no passport, and gated data refuses requests without
// one. Access is checked against the refcloud's database on every request, so one passport serves throughout.

import { expect, test } from "@playwright/test";

import { setVisaRequest } from "../src/admin";
import { loadConfig } from "../src/config";
import {
  dataConnectTableData,
  dataConnectTables,
  drsObject,
  GENOMES,
  refgetMetadata,
  refgetSequence,
  REFGET_CONFORMANCE,
  registeredServices,
  serviceInfo,
  SERVICE_INFO_PATHS,
} from "../src/ga4gh";
import { cleanUpTestUsers, newResearcherContext, researchers } from "../src/journey";
import {
  expectDatasetStatus,
  logIn,
  logOut,
  passport,
  register,
  requestDatasetAccess,
  subject,
} from "../src/researcher";

const config = loadConfig();
const { approved, denied } = researchers(config);

test.describe.configure({ mode: "serial" });
cleanUpTestUsers(config);

test("researchers get, are denied, and lose access to 1000 Genomes; open data needs none", async ({
  page,
  request,
  browser,
}) => {
  const deniedContext = await newResearcherContext(browser, config);
  const deniedPage = await deniedContext.newPage();

  try {
    await test.step("both researchers register and request access to 1000 Genomes", async () => {
      await register(page, approved);
      await requestDatasetAccess(page, GENOMES.name);
      await register(deniedPage, denied);
      await requestDatasetAccess(deniedPage, GENOMES.name);
    });

    const approvedToken = await test.step("both copy their passports", async () => passport(page));

    const deniedToken = await passport(deniedPage);

    await test.step("neither can read 1000 Genomes before the admin decides", async () => {
      expect((await drsObject(request, GENOMES.drsObject, approvedToken)).status()).toBe(403);
      expect((await drsObject(request, GENOMES.drsObject, deniedToken)).status()).toBe(403);
    });

    await test.step("the admin approves one request and denies the other", async () => {
      await setVisaRequest(config, "approve", subject(approvedToken), GENOMES.visaId);
      await setVisaRequest(config, "deny", subject(deniedToken), GENOMES.visaId);
    });

    await test.step("Browse Datasets shows each their status", async () => {
      await expectDatasetStatus(page, GENOMES.name, "Approved");
      await expectDatasetStatus(deniedPage, GENOMES.name, "Denied");
    });

    await test.step("DRS: the approved researcher reads the object with the same passport; the denied one can't", async () => {
      const response = await drsObject(request, GENOMES.drsObject, approvedToken);
      expect(response.status()).toBe(200);
      expect(((await response.json()) as { id: string }).id).toBe(GENOMES.drsObject);
      expect((await drsObject(request, GENOMES.drsObject, deniedToken)).status()).toBe(403);
    });

    await test.step("Data Connect: only the approved researcher sees and reads the dataset's table", async () => {
      expect(await dataConnectTables(request, approvedToken)).toContain(GENOMES.drsTable);
      const data = await dataConnectTableData(request, GENOMES.drsTable, approvedToken);
      expect(data.status()).toBe(200);
      expect(((await data.json()) as { data: unknown[] }).data.length).toBeGreaterThan(0);

      // a table the researcher can't read is reported as not found, like a missing one, so restricted tables can't be
      // discovered (core-api's DataConnectTableService)
      expect(await dataConnectTables(request, deniedToken)).not.toContain(GENOMES.drsTable);
      expect((await dataConnectTableData(request, GENOMES.drsTable, deniedToken)).status()).toBe(404);
    });

    await test.step("open data needs no passport: refget's conformance sequences, found through Data Connect", async () => {
      const data = await dataConnectTableData(request, REFGET_CONFORMANCE.sequenceTable);
      expect(data.status()).toBe(200);
      // Data Connect gives a bigint as a string (its data model's type mapping); refget gives a number
      const rows = ((await data.json()) as { data: { id: string; length: string }[] }).data;
      expect(rows.length).toBeGreaterThan(0);
      const sequence = { id: rows[0].id, length: Number(rows[0].length) };

      const metadata = await refgetMetadata(request, sequence.id);
      expect(metadata.status()).toBe(200);
      expect(((await metadata.json()) as { metadata: object }).metadata).toHaveProperty("length", sequence.length);

      const end = Math.min(10, sequence.length);
      const slice = await refgetSequence(request, sequence.id, 0, end);
      expect(slice.status()).toBe(200);
      expect(await slice.text()).toHaveLength(end);
    });

    await test.step("the service registry lists the services, and each describes itself", async () => {
      const artifacts = (await registeredServices(request)).map((service) => service.type.artifact);
      for (const artifact of ["drs", "refget", "data-connect"]) {
        expect(artifacts).toContain(artifact);
      }
      for (const [artifact, path] of Object.entries(SERVICE_INFO_PATHS)) {
        const response = await serviceInfo(request, path);
        expect(response.status(), path).toBe(200);
        expect(((await response.json()) as { type: { artifact: string } }).type.artifact, path).toBe(artifact);
      }
    });

    await test.step("gated data refuses requests without a passport (Data Connect hides its tables)", async () => {
      expect((await drsObject(request, GENOMES.drsObject)).status()).toBe(401);
      expect((await dataConnectTableData(request, GENOMES.drsTable)).status()).toBe(404);
    });

    await test.step("the approved researcher logs out and back in, still approved", async () => {
      await logOut(page);
      await logIn(page, approved);
      await expectDatasetStatus(page, GENOMES.name, "Approved");
    });

    await test.step("the admin revokes access: DRS refuses the same passport, and the UI shows Revoked", async () => {
      await setVisaRequest(config, "revoke", subject(approvedToken), GENOMES.visaId);
      expect((await drsObject(request, GENOMES.drsObject, approvedToken)).status()).toBe(403);
      await expectDatasetStatus(page, GENOMES.name, "Revoked");
    });
  } finally {
    await deniedContext.close();
  }
});
