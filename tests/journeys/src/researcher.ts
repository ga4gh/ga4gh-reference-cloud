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
