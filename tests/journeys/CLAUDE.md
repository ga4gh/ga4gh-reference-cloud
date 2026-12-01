# Project Guide: GA4GH Reference Cloud Journey Tests

## Project Overview & Architecture

Journey tests: a suite that drives a live refcloud as researchers (a browser) and an admin (the admin CLI), and calls the GA4GH APIs directly with the researcher's passport. It runs against any helm deployment, during deployments, not in CI (spec 0016).

* **Tech Stack:** TypeScript, Playwright Test, Node 24

### How It Works

* **One profile, everywhere, production included:** there are no standing test accounts. Each run deletes leftovers (`beforeAll`), registers its researchers through the UI, and deletes them at the end (`afterAll`, even after a failure), checking a second delete finds nothing. `refcloud user delete --email ... --if-exists -y` does the deleting.
* **Configuration** is only from the environment (`src/config.ts`): the base URL, email and password are always required, with no defaults that could point at a real deployment or hold a real account. The real test mailbox is never committed: it's in the Secret (or environment) of staging and production; locally any `example.org` address works. The denied researcher is the email's plus-address (`plusAddress`).
* **The public URL only** (decision 17): every page and API request goes to `REFCLOUD_JOURNEY_BASE_URL`, never to in-cluster addresses, even when the suite runs in the cluster. The only internal path is the admin's `kubectl exec`.
* **Admin steps** (`src/admin.ts`) run `kubectl exec deploy/refcloud-admin-cli -- refcloud ...`, with no shell. Their output can hold real researchers' details, so `onlyTestUsers` keeps only lines about the suite's users before anything is returned, logged or put in an error. Never print raw admin output.
* **Access isn't in the passport:** core-api checks a researcher's access requests in its database, by the passport's subject, on every request (Task 4, decision 4). An approval or revocation takes effect on the next call, with the same passport.
* **Researcher steps** (`src/researcher.ts`) use the UI's Kratos forms by Kratos's field names (`traits.email`, `password`, `method=password`), and the UI's own labels and roles elsewhere. The passport is read from View Passport Token, as a researcher copies it.
* **TLS:** `REFCLOUD_JOURNEY_IGNORE_TLS_ERRORS=1` is refused unless the host is `*.localhost`.
* **Traces only locally** (`config.local`, a `*.localhost` host): a Playwright trace records typed values (the test password), request bodies (Kratos's registration) and headers (the passport), with no way to redact them, so staging and production keep only screenshots (password fields show as dots). Checked in Task 4: the password was in three files of a failure's trace.
* Journeys run one at a time, in order (`workers: 1`, serial): they share the test accounts and change the deployment's state. Each is a file with one test of many `test.step`s, its own users, and `cleanUpTestUsers(config)` (`src/journey.ts`): leftovers deleted before, users deleted after (with the check), and any run the journey `trackRun`s cancelled and awaited first. The second researcher gets their own browser context (`newResearcherContext`).
* **What the API answers** (checked against a live deployment in Task 6; assert these, they're deliberate):
  * no passport: DRS and WES answer 401;
  * a Data Connect table the caller can't read (with or without a passport) is **404**, like a missing one, so restricted tables can't be discovered, and it's absent from `/tables`;
  * another researcher's WES run is 404 (`WesRunService`: anyone else's run is reported as not found);
  * Data Connect gives a bigint as a **string** (the data model's type mapping, e.g. refget's `length`); refget gives a number;
  * DRS's checksum for the 1000 Genomes objects is S3's **ETag** (onboarding records it), which is the MD5 for a file uploaded in one part (`drsMd5`).
* **Compute** picks the first platform on Browse Compute Platforms that's healthy and allowlists `refcloud:bundled/drs-checksum` (`usablePlatform`, its ID from its WES URL), and skips the journey with the reason when there's none (decision 10). Runs are submitted through WES (as researchers do), followed and cancelled on their pages, and the report is downloaded from the page.

### Directory Layout

* `journeys/` - the journeys (`*.spec.ts`)
* `src/` - configuration, the admin CLI runner, the researcher's UI steps, GA4GH API calls

---

## Core Commands

### Development & Build

* Install: `npm ci`, then once `npx playwright install chromium`
* Run against local helm mode: see `README.md` (the environment variables)

### Code Quality & Validation

All tools are pinned (`package-lock.json`, and the semgrep version in `package.json`).

* Check formatting (Prettier): `npm run format:check`
* Run linter (ESLint: typescript-eslint, `eslint-plugin-playwright` for `journeys/`): `npm run lint`
* Run type check: `npm run typecheck` (TypeScript 6, as `typescript-eslint` needs, aliased from `@typescript/typescript6`)
* Audit dependencies (high and above): `npm run audit:deps`
* Run security rules (Semgrep, via `uvx`): `npm run semgrep`. It names the suite's files explicitly: Semgrep's default ignore list skips every path under `tests/` (matched from the repository root), so scanning the directory would scan nothing.
* Fix formatting and auto-fixable lint errors: `npm run format && npm run lint:fix`

### Testing

* The suite is the test: `npx playwright test` (one journey: `npx playwright test journeys/data-access.spec.ts`). A failure's trace and screenshot are in `test-results/`.

---

## ⚠️ Behavioral Guardrails & Rules

* Never commit a real account's email or password, or put them in an error message, log or report.
* Never run the suite against staging or production yourself: the user does, during deployments.
* Reports, traces and screenshots must only show the suite's own users: don't visit pages that list other users' data, and filter admin output.
