// The GA4GH APIs, called directly as a researcher's own client would (curl, a workflow engine): through the
// deployment's public URL, with the passport as a bearer token (or none, for open data and the refusals).

import type { APIRequestContext, APIResponse } from "@playwright/test";

// what the journeys use from the curated datasets
export const GENOMES = {
  name: "1000 Genomes",
  visaId: "ga4gh_visa:aws_opendata_registry_1000_genomes",
  // the compute demo's input (onboarding uses the S3 file names as DRS IDs)
  drsObject: "HG00096.mapped.ILLUMINA.bwa.GBR.exome.20120522.bam.bai",
  drsTable: "refcloud.aws_opendata_registry_1000_genomes.drs_object",
};

// open data (no visa): the refget conformance sequences
export const REFGET_CONFORMANCE = {
  sequenceTable: "refcloud.ga4gh_refget_sequences_v2_conformance.refget_sequence",
};

// the bundled workflow every compute journey runs (compute/workflows/nextflow/drs-checksum): a checksum of one DRS
// object, written to checksum-report.json
export const DRS_CHECKSUM = { workflowUrl: "refcloud:bundled/drs-checksum", report: "checksum-report.json" };

// a WES run's states once it's ended (any other means it isn't finished yet)
export const FINISHED_STATES = new Set(["COMPLETE", "EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED", "PREEMPTED"]);

function bearer(token: string | undefined): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function segment(value: string): string {
  return encodeURIComponent(value);
}

// ---- DRS

export function drsObject(request: APIRequestContext, id: string, token?: string): Promise<APIResponse> {
  return request.get(`/ga4gh/drs/v1/objects/${segment(id)}`, { headers: bearer(token) });
}

// the object's MD5, as DRS reports it: an md5 checksum, or else S3's ETag, which is the file's MD5 when it was uploaded
// in one part (a multipart upload's ETag has a "-<parts>" suffix, and isn't an MD5). onboarding records the ETag
export async function drsMd5(request: APIRequestContext, id: string, token: string): Promise<string> {
  const response = await drsObject(request, id, token);
  if (!response.ok()) {
    throw new Error(`DRS answered ${response.status()} for ${id}`);
  }
  const object = (await response.json()) as { checksums: { type: string; checksum: string }[] };
  const md5 = object.checksums.find((checksum) => checksum.type.toLowerCase() === "md5");
  const etag = object.checksums.find((checksum) => checksum.type.toLowerCase() === "etag");
  const checksum = md5?.checksum ?? etag?.checksum.replace(/"/g, "");
  if (!checksum || !/^[0-9a-f]{32}$/i.test(checksum)) {
    throw new Error(
      `DRS has no MD5 for ${id} (checksums: ${object.checksums.map((c) => `${c.type}=${c.checksum}`).join(", ")})`,
    );
  }
  return checksum.toLowerCase();
}

// ---- Data Connect

export async function dataConnectTables(request: APIRequestContext, token?: string): Promise<string[]> {
  const response = await request.get("/ga4gh/data-connect/v1/tables", { headers: bearer(token) });
  if (!response.ok()) {
    throw new Error(`Data Connect's table list answered ${response.status()}`);
  }
  const body = (await response.json()) as { tables: { name: string }[] };
  return body.tables.map((table) => table.name);
}

export function dataConnectTableData(request: APIRequestContext, table: string, token?: string): Promise<APIResponse> {
  return request.get(`/ga4gh/data-connect/v1/table/${segment(table)}/data`, { headers: bearer(token) });
}

// ---- refget

export function refgetMetadata(request: APIRequestContext, id: string): Promise<APIResponse> {
  return request.get(`/ga4gh/refget/v2/sequence/${segment(id)}/metadata`);
}

export function refgetSequence(
  request: APIRequestContext,
  id: string,
  start: number,
  end: number,
): Promise<APIResponse> {
  return request.get(`/ga4gh/refget/v2/sequence/${segment(id)}?start=${start}&end=${end}`);
}

// ---- the service registry and service-info

export type RegisteredService = { id: string; name: string; url: string; type: { artifact: string } };

export async function registeredServices(request: APIRequestContext): Promise<RegisteredService[]> {
  const response = await request.get("/ga4gh/service-registry/v1/services");
  if (!response.ok()) {
    throw new Error(`the service registry answered ${response.status()}`);
  }
  return (await response.json()) as RegisteredService[];
}

// each service's service-info, at the path its specification gives it
export const SERVICE_INFO_PATHS: Record<string, string> = {
  drs: "/ga4gh/drs/v1/service-info",
  refget: "/ga4gh/refget/v2/sequence/service-info",
  "data-connect": "/ga4gh/data-connect/v1/service-info",
  "service-registry": "/ga4gh/service-registry/v1/service-info",
};

export function serviceInfo(request: APIRequestContext, path: string): Promise<APIResponse> {
  return request.get(path);
}

// ---- WES

export function wesServiceInfo(request: APIRequestContext, platformId: string): Promise<APIResponse> {
  return request.get(`/ga4gh/wes/${segment(platformId)}/v1/service-info`);
}

// submits drs-checksum on one DRS object, as the compute demo does; returns the run's ID
export async function submitDrsChecksum(
  request: APIRequestContext,
  platformId: string,
  drsUri: string,
  token: string,
): Promise<string> {
  const response = await request.post(`/ga4gh/wes/${segment(platformId)}/v1/runs`, {
    headers: bearer(token),
    multipart: {
      workflow_url: DRS_CHECKSUM.workflowUrl,
      workflow_type: "NFL",
      workflow_type_version: "DSL2",
      workflow_params: JSON.stringify({ input: drsUri }),
      tags: JSON.stringify({ purpose: "refcloud journey tests" }),
    },
  });
  if (!response.ok()) {
    throw new Error(`WES refused the run (${response.status()}): ${await response.text()}`);
  }
  return ((await response.json()) as { run_id: string }).run_id;
}

export function wesRuns(request: APIRequestContext, platformId: string, token?: string): Promise<APIResponse> {
  return request.get(`/ga4gh/wes/${segment(platformId)}/v1/runs`, { headers: bearer(token) });
}

export function wesRun(
  request: APIRequestContext,
  platformId: string,
  runId: string,
  token: string,
): Promise<APIResponse> {
  return request.get(`/ga4gh/wes/${segment(platformId)}/v1/runs/${segment(runId)}`, { headers: bearer(token) });
}

export async function wesRunState(
  request: APIRequestContext,
  platformId: string,
  runId: string,
  token: string,
): Promise<string> {
  const response = await request.get(`/ga4gh/wes/${segment(platformId)}/v1/runs/${segment(runId)}/status`, {
    headers: bearer(token),
  });
  if (!response.ok()) {
    throw new Error(`WES answered ${response.status()} for run ${runId}'s status`);
  }
  return ((await response.json()) as { state: string }).state;
}

export function cancelWesRun(
  request: APIRequestContext,
  platformId: string,
  runId: string,
  token: string,
): Promise<APIResponse> {
  return request.post(`/ga4gh/wes/${segment(platformId)}/v1/runs/${segment(runId)}/cancel`, {
    headers: bearer(token),
  });
}
