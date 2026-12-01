// The GA4GH APIs, called directly as a researcher's own client would (curl, a workflow engine): through the
// deployment's public URL, with the passport as a bearer token.

import type { APIRequestContext, APIResponse } from "@playwright/test";

// what the journeys use from the curated datasets
export const GENOMES = {
  name: "1000 Genomes",
  visaId: "ga4gh_visa:aws_opendata_registry_1000_genomes",
  // the compute demo's input (onboarding uses the S3 file names as DRS IDs)
  drsObject: "HG00096.mapped.ILLUMINA.bwa.GBR.exome.20120522.bam.bai",
};

function bearer(token: string | undefined): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function drsObject(request: APIRequestContext, id: string, token?: string): Promise<APIResponse> {
  return request.get(`/ga4gh/drs/v1/objects/${encodeURIComponent(id)}`, { headers: bearer(token) });
}
