// What a researcher does in the researcher UI, in the browser. The forms are Kratos's (their inputs carry Kratos's field
// names: traits.email, password, ...), rendered by the UI's Flow component.

import { expect, type Locator, type Page } from "@playwright/test";

export type Researcher = { email: string; password: string; firstName: string; lastName: string };

// the passport's form: three base64url parts
const JWT = /^[\w-]+\.[\w-]+\.[\w-]+$/;

// registers through /registration (one screen: email, name and password), ending logged in. Kratos's session hook
// logs the new account in; the UI then goes home, or to /verification, which the refcloud doesn't require
export async function register(page: Page, researcher: Researcher): Promise<void> {
  await page.goto("/registration");
  await page.locator('input[name="traits.email"]').fill(researcher.email);
  await page.locator('input[name="traits.name.first"]').fill(researcher.firstName);
  await page.locator('input[name="traits.name.last"]').fill(researcher.lastName);
  await page.locator('input[name="password"]').fill(researcher.password);
  await page.locator('button[name="method"][value="password"]').click();
  await page.waitForURL((url) => !url.pathname.startsWith("/registration"), { timeout: 30_000 });
  if (new URL(page.url()).pathname.startsWith("/verification")) {
    await page.goto("/");
  }
  await expect(logoutLink(page)).toBeVisible();
}

export async function logIn(page: Page, researcher: Researcher): Promise<void> {
  await page.goto("/login");
  await page.locator('input[name="identifier"]').fill(researcher.email);
  await page.locator('input[name="password"]').fill(researcher.password);
  await page.locator('button[name="method"][value="password"]').click();
  await expect(logoutLink(page)).toBeVisible({ timeout: 30_000 });
}

export async function logOut(page: Page): Promise<void> {
  await logoutLink(page).click();
  await page.waitForURL((url) => url.pathname.startsWith("/login") || url.pathname === "/");
  await expect(logoutLink(page)).toBeHidden();
}

function logoutLink(page: Page): Locator {
  return page.getByRole("link", { name: "Logout" });
}

// a dataset's card on Browse Datasets, by its name
export async function datasetCard(page: Page, name: string): Promise<Locator> {
  if (!new URL(page.url()).pathname.startsWith("/datasets")) {
    await page.goto("/datasets");
  }
  const card = page.locator(".card", { has: page.getByRole("heading", { name, exact: true }) });
  await expect(card).toBeVisible({ timeout: 30_000 });
  return card;
}

export async function requestDatasetAccess(page: Page, name: string): Promise<void> {
  const card = await datasetCard(page, name);
  await card.getByRole("button", { name: "Request Access" }).click();
  await expect(card.getByText("Requested", { exact: true })).toBeVisible({ timeout: 30_000 });
}

// the access status a dataset's card shows (NotRequested, Requested, Approved, Denied, Revoked, or Open Access)
export async function expectDatasetStatus(page: Page, name: string, status: string): Promise<void> {
  await page.goto("/datasets");
  const card = await datasetCard(page, name);
  await expect(card.getByText(status, { exact: true })).toBeVisible({ timeout: 30_000 });
}

// the passport, as a researcher copies it from View Passport Token
export async function passport(page: Page): Promise<string> {
  await page.goto("/passport");
  const encoded = page.locator("p.font-mono code");
  await expect(encoded).toHaveText(JWT, { timeout: 30_000 });
  return (await encoded.innerText()).replace(/\s/g, "");
}

// the passport's subject: the researcher's user ID (their Kratos identity ID)
export function subject(token: string): string {
  const payload = JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8")) as { sub?: unknown };
  if (typeof payload.sub !== "string" || !payload.sub) {
    throw new Error("the passport has no subject");
  }
  return payload.sub;
}

// ---- compute

export type Platform = { id: string; name: string };

// the first platform on Browse Compute Platforms that's healthy and allowlists the workflow, or null. its ID is read
// from its WES URL (https://<host>/ga4gh/wes/<id>/v1)
export async function usablePlatform(page: Page, workflowUrl: string): Promise<Platform | null> {
  await page.goto("/compute-platforms");
  // the page lists the enabled platforms once loaded, or says there are none
  await expect(page.locator(".card").first().or(page.getByText("No compute platforms are available yet."))).toBeVisible(
    {
      timeout: 30_000,
    },
  );
  for (const card of await page.locator(".card").all()) {
    const healthy = await card.getByText("healthy", { exact: true }).isVisible();
    const offers = (await card.locator("code").allInnerTexts()).some((text) => text.trim() === workflowUrl);
    if (!healthy || !offers) {
      continue;
    }
    const wesUrl = (await card.locator("code").allInnerTexts()).find((text) => /\/ga4gh\/wes\/[^/]+\/v1$/.test(text));
    const id = wesUrl?.match(/\/ga4gh\/wes\/([^/]+)\/v1$/)?.[1];
    const name = (await card.locator(".card-title").innerText()).trim();
    if (id) {
      return { id: decodeURIComponent(id), name };
    }
  }
  return null;
}

export async function requestPlatformAccess(page: Page, platform: Platform): Promise<void> {
  await page.goto("/compute-platforms");
  const card = page.locator(".card", { has: page.getByRole("heading", { name: platform.name, exact: true }) });
  await card.getByRole("button", { name: "Request Access" }).click();
  await expect(card.getByText("Requested", { exact: true })).toBeVisible({ timeout: 30_000 });
}

// a run's page, and its state as the page labels it (e.g. Complete, Cancelled)
export async function openRun(page: Page, platformId: string, runId: string): Promise<void> {
  await page.goto(`/workflow-runs/${encodeURIComponent(platformId)}/${encodeURIComponent(runId)}`);
  await expect(page.getByRole("heading", { name: "Workflow Run" })).toBeVisible({ timeout: 30_000 });
}

function runState(page: Page): Locator {
  return page.locator("section").first().locator(".ga4gh-status");
}

// waits, on the run's page (which refreshes itself while the run is active), until it shows one of the states
export async function waitForRunState(page: Page, states: string[], timeoutMs: number): Promise<string> {
  const pattern = new RegExp(`^(${states.join("|")})$`);
  await expect(runState(page)).toHaveText(pattern, { timeout: timeoutMs });
  return (await runState(page).innerText()).trim();
}

// downloads one of the run's outputs from its page, as the researcher would; returns its contents
export async function downloadOutput(page: Page, fileName: string): Promise<string> {
  const row = page.getByRole("row").filter({ hasText: fileName });
  const download = page.waitForEvent("download");
  await row.getByRole("link", { name: "Download" }).click();
  const file = await (await download).createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of file) {
    chunks.push(Buffer.from(chunk as Uint8Array));
  }
  return Buffer.concat(chunks).toString("utf8");
}

// cancels the run from its page, confirming in the dialog
export async function cancelRunFromPage(page: Page): Promise<void> {
  await page.getByRole("button", { name: "Cancel run" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Cancel run" }).click();
}

// the run IDs listed on View Workflow Runs (each run's link carries its full ID as its title)
export async function listedRuns(page: Page): Promise<string[]> {
  await page.goto("/workflow-runs");
  await expect(page.getByRole("table").or(page.getByText(/haven't submitted any workflow runs/))).toBeVisible({
    timeout: 30_000,
  });
  return page.locator("table a[title]").evaluateAll((links) => links.map((link) => link.getAttribute("title") ?? ""));
}
