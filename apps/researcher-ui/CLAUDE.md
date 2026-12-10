# Project Guide: GA4GH Reference Cloud Researcher UI

## Project Overview & Architecture

This repo serves as the researcher UI for the refcloud.

* **Tech Stack:** Next JS, TypeScript, Tailwind

### Directory Layout
* `app/` - Next JS app router
* `components/` - reusable React components
* `public/` - public web/art assets
* `styles/` - Global CSS styles
* `utils/` - resuable functions

---

## Core Commands

### Development & Build

* Start local dev server: `npm run dev`

### Code Quality & Validation

All tools are pinned (`package-lock.json`, and the semgrep version in `package.json`), so local runs match CI (`.github/workflows/static-analysis-researcher-ui.yml`, which also runs weekly). Each command fails on any problem, warnings included.

* Check formatting (Prettier): `npm run format:check`
* Run linter (ESLint, `eslint-config-next` core-web-vitals + typescript): `npm run lint`
* Run type check: `npm run typecheck`
* Audit dependencies (fails at high severity and above, dev dependencies included): `npm run audit:deps`
* Run security rules (Semgrep, via `uvx`, so uv must be installed): `npm run semgrep`
* Fix formatting and auto-fixable lint errors: `npm run format && npm run lint:fix`
* TypeScript runs side by side: `tsc` is TypeScript 7 (aliased as `@typescript/native`), while the `typescript` package is aliased to `@typescript/typescript6`, because `typescript-eslint` (and `next build`'s type check) need the TS 6 API. Don't "fix" the alias until typescript-eslint supports TS 7.
* Prettier formats code only; Markdown and `tsconfig.json` are excluded (`.prettierignore`).
* Don't silence a rule (`eslint-disable`, `@ts-expect-error`) without a `--` reason; prefer a real fix.

### Testing

Tests run in CI on every pull request that changes the UI (`.github/workflows/test-researcher-ui.yml`, required check `Test (researcher-ui)`), followed by the production build (`next build`). `./scripts/refcloud-test.sh researcher-ui` runs the same from the repo root.

* Run all tests (Vitest): `npm test`. With coverage (reported, no threshold): `npm run test:coverage` (report in `coverage/`).
* Run specific tests: `npx vitest run utils/passportVisa.test.ts`, or by name: `npx vitest run -t assertionStatus`. Watch mode: `npx vitest`.
* Tests sit next to the code they test, as `*.test.ts(x)`. Config: `vitest.config.mts` (the `@/` import alias, Node environment). ESLint ignores the generated `coverage/`.
* Component tests start with `// @vitest-environment jsdom` and use React Testing Library (`@testing-library/react`, `user-event`), calling `cleanup()` after each test. They replace the page's surroundings with `vi.mock`: `AppLayout`, `useEnv`, `usePassportToken` and `next/link` (see `WorkflowRunsClient.test.tsx`). jsdom has no `<dialog>` `showModal`/`close`: the test adds them (`CancelRunButton.test.tsx`).
* API routes are tested through their handlers (`app/api/ga4gh/proxyRoutes.test.ts`): `next/headers` mocked for the passport cookie, `fetch` stubbed as core-api, `NextRequest` and a `params` promise as Next passes them.
* A test that pins a fixed bug says so in a comment (what used to happen, and the spec).

## Things to Note:

* The Hydra admin API (port 4445) is called directly from server-side code and never goes through Caddy.
* Hydra redirect URIs must match the client registration in refcloud-setup.sh exactly.
* The /api/.ory proxy forwards to ORY_SDK_URL.

### GA4GH API proxy routes

The browser never calls core-api's GA4GH APIs directly: the passport lives in the `access_token` cookie, so requests go through Next.js API routes that forward to `REFCLOUD_API_BASE_URL`. Every proxy below sends `Authorization: Bearer <passport>` when the cookie is set and forwards **anonymously** otherwise (core-api then serves only platform-wide data and open datasets). Statuses and error bodies are passed through unchanged; the proxy returns 502 only when core-api is unreachable. An invalid or expired passport gets a 401 from core-api, even for open data.

| UI route | core-api endpoint |
|---|---|
| `/api/data-connect/table/[name]/data?page_token=` | Data Connect `GET /ga4gh/data-connect/v1/table/{name}/data` |
| `/api/ga4gh/drs/v1/objects/[id]` | DRS `GET /ga4gh/drs/v1/objects/{id}` |
| `/api/ga4gh/drs/v1/objects/[id]/manifest-content` | DRS manifest content (adds `Content-Disposition`, so it downloads as a file) |
| `/api/ga4gh/refget/v2/sequence/[id]?start=&end=` | refget sequence, streamed as plain text |
| `/api/ga4gh/refget/v2/sequence/[id]/metadata` | refget sequence metadata |
| `/api/datasets/[id]/manifests?page=&size=` | refcloud `GET /datasets/{id}/manifests` |
| `/api/ga4gh/wes/[platformId]/v1/runs?page_size=&page_token=` | WES `GET /runs` (each run with its `workflow_url`, a refcloud extension) |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]` | WES `GET /runs/{run_id}` (the run log) |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]/status` | WES `GET /runs/{run_id}/status` |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]/tasks?page_size=&page_token=` | WES `GET /runs/{run_id}/tasks` |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]/cancel` (POST) | WES `POST /runs/{run_id}/cancel` |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]/logs/[stdout\|stderr]?download=1` | the refcloud's WES log endpoint: the engine's console output, streamed as text (saved as `<run id>-<stream>.log` with `download=1`) |
| `/api/ga4gh/wes/[platformId]/v1/runs/[runId]/outputs/[...path]` | the refcloud's WES output download, streamed with core-api's `Content-Disposition` |
| `/api/ga4gh/tes/[platformId]/v1/tasks/[id]?view=` | TES `GET /tasks/{id}` (`FULL` has each executor's stdout and stderr) |

* The WES and TES routes (My Runs, spec 0014) share `utils/api/ga4ghProxy.ts`: `forwardToCoreApi` forwards with the passport, passes only the query parameters a route names, and streams bodies when asked. `encodeSegments` encodes each path segment and refuses empty, `.` and `..` ones (`400`). There's deliberately no proxy for `POST /runs`: the UI doesn't submit runs. Cancel is the only POST, and the passport cookie is `SameSite=Lax`, so another site's form can't send it.
* The UI never follows Data Connect's `next_page_url`: it takes the `page_token` from it and calls its own proxy. `pagination` is omitted on the last page.
* Manifest downloads go through the manifest-content proxy (`components/drs/DrsObjectDownloadButton.tsx` rewrites refcloud manifest access URLs to it), because a plain browser link can't send the passport.

### Datasets and compute platforms (Kratos session)

`/datasets` and `/compute-platforms` call core-api's refcloud endpoints with the researcher's **Kratos session** (`X-Session-Token` from the `ory_kratos_session` cookie), not the passport: the server page fetches over `REFCLOUD_API_BASE_URL` (`utils/api/datasets.ts`, `utils/api/computePlatforms.ts`), and the browser goes through `/api/datasets`, `/api/compute-platforms` and their `[id]/request-access` routes.

* Request access returns the dataset or platform with the user's request, new or already existing, so a second click is harmless. Unknown IDs are `404`.
* Visa types, the access-status enum and the status pill classes are shared in `utils/passportVisa.ts`.
* **Browse Compute Platforms** (`components/pages/compute-platforms/`) lists the **enabled** platforms with their health (as in WES/TES service-info), platform type, WES and TES URLs, allowlisted workflows (the exact `workflow_url` to submit), the user's limits and their access status. Every platform has a visa (no open-access compute).
* `EnvProvider` renders the app only after fetching `/api/config/env` on the client, so pages are rendered in the browser, not in the server's HTML.

### Workflow runs pages (`/workflow-runs`, spec 0014)

The UI is a WES and TES client here, with the passport, through the proxy routes above; only the platforms come from `/api/compute-platforms` (Kratos session). Both pages wait for `usePassportToken().isTokenLoaded` before their first WES call. Shared types and helpers are in `utils/workflowRuns.ts`.

* **The list** (`WorkflowRunsClient.tsx`): each approved platform's runs (`GET /runs`, 20 at a time), merged newest first by `submitted_time` (`mergeRuns`, which holds back runs older than a platform's unloaded pages). It refreshes every 10 s while any run isn't finished.
* **A run's page** (`/workflow-runs/[platformId]/[runId]`, `WorkflowRunClient.tsx`): one page with sections:
  * the overview, with `CancelRunButton.tsx` while the run can be cancelled;
  * outputs, downloaded through the outputs proxy (`outputDownloadPath`), never core-api's own `url`;
  * tasks (`RunTasksSection.tsx`), with each task's state from TES `MINIMAL`, and `FULL` when opened, for its executors' output;
  * logs (`RunLogsSection.tsx`), showing the last 500 lines (`LOG_LINES_SHOWN`) and saying so, with a download of the whole file.

  While the run isn't finished, it checks `/status` every 5 s and fetches the run log again when the state changes.
* Effects fetch first and set state in their callbacks: the `react-hooks/set-state-in-effect` lint rule refuses an effect that calls a state-setting helper directly.

### Explore Data page (`/data-connect`)

* `components/pages/data-connect/DataConnectClient.tsx` holds the dataset and table dropdowns. Datasets and their readable tables come from `/api/datasets` (`tables`, `hasManifests`); the platform-wide `refcloud.platform.datasets` table is a fixed "Platform" entry. The selection is kept in the URL (`?dataset=<id>&table=<table type | drs-manifests>`).
* Data Connect tables render dynamically in `DataConnectTable.tsx`: columns come from `data_model.properties` in order, with Next/Previous paging only (Data Connect gives no total count).
* **Renderer registry** (`components/pages/data-connect/tableRenderers.tsx`): maps `table type → column → renderer`, deciding which cells become links (`drs_object`/`refget_sequence` `id` and `drs_uri` open the DRS or refget modal). A renderer returning `undefined`, or any unlisted type or column, falls back to the default rendering. Add a table type here to give it links.
* **"DRS IDs by Manifest"** (`DrsManifestTable.tsx`) is not backed by Data Connect: it uses core-api `GET /datasets/{id}/manifests` (via `/api/datasets/[id]/manifests`), because the Data Connect `drs_object` table has no manifest content. It is offered only when the dataset's `hasManifests` is `true` and keeps its own page/size pagination.
* Shared modals: `components/drs/DrsObjectModal.tsx` (with `DrsObjectDownloadButton.tsx`) and `components/refget/RefgetSequenceModal.tsx` (metadata plus start/end slicing).

<!-- BEGIN:nextjs-agent-rules -->

# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->
