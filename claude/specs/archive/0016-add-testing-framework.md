# Feature Spec: A testing framework: unit, integration and journey tests

**Branch:** `ja-iss-47-testing-framework`

**Linked GitHub Issue:** [Issue 47](https://github.com/ga4gh/ga4gh-reference-cloud/issues/47)

## Objective

Test the refcloud at three layers, designed once for every app (item 5 of the [milestones](../../../docs/milestones/2026-12-18-Compute-Milestones.md), widened to the whole of issue 47):

1. **Unit tests**, for every app, on every pull request;
2. **integration tests**, against real dependencies (Postgres with the Liquibase schema, Kratos) started by the tests themselves, on every pull request;
3. **journey tests**: a suite, shipped as its own Docker image, that drives a live refcloud the way researchers and an admin do (a browser for the researcher, the APIs for the backend services, the admin CLI for the admin), creating its test users at the start and deleting them at the end. It runs inside the cluster of any helm deployment, with `helm test`: local helm mode, staging, production. The user runs it during deployments, not in CI.

**Done when:**

* every app's unit and integration tests run on every pull request that touches it, in `test-<app>.yml` workflows with required `Test (<app>)` jobs, and the docs site and researcher UI builds run there too;
* the admin CLI and the researcher UI have test runners and a first set of tests on their riskiest logic; core-api has the Spring slice and repository tests deferred in [spec 0008](../archive/0008-add-compute-wes-tes.md) (Future Directions);
* the journey image runs the full battery (below) with `helm test` in local helm mode and on staging, and leaves no test users behind;
* each app's `CLAUDE.md` and `README.md` say how to run its tests (filling the "TBD" testing sections), and spec 0010 runs the journeys during the production rollout.

**Out of scope:**

* **Journey tests in CI** (decided 2026-12-01, the user): they run during deployments.
* **Running the journeys from outside the cluster** (decided 2026-12-01, the user), e.g. to test networking or a WAF from another network: `helm test` only for now. See Future Directions.
* **Native mode** for the journeys: they need a helm deployment.
* Tests for the bash scripts (`scripts/`) and the setup image (`deploy/helm/setup/`), beyond today's shellcheck. See Future Directions.

## Context

**Found 2026-12-01** (reading the repo, and running core-api's tests):

* **What runs today:**

  | App | Tests | In CI on pull requests |
  |-|-|-|
  | core-api | 330 TestNG unit tests (28 classes); all pass, ~13 s locally (`HostProcessRunnerTest` 4 s) | compiled only (`static-analysis-core-api.yml`: `compileTestJava`) |
  | admin-cli | none, no runner (`pyproject.toml`) | — |
  | researcher-ui | none, no runner (Next.js 16, React 19) | — |
  | docs | none | — |

* **Builds that only run after merging:** the docs site's build (which fails on a broken link) and the researcher UI's `next build` run only when `develop` builds the images, not on pull requests.
* **Ad hoc checks so far,** none kept in the repo: throwaway Postgres (`postgres:18-alpine` with the full changelog, which needs the `data_connect_reader` role first) and Kratos (`DSN=memory`) containers; a scratch TestNG class booting core-api with a local JWKS standing in for Hydra; stand-in stacks with headless Chrome for the UI; the compute demo script; the user's manual checklists.
* **A user's data:**
  * Kratos: the identity (the user ID is its ID; the passport's `sub`);
  * refcloud: `passport_user` (its access requests in `passport_user_visa_assertion` are deleted with it, `ON DELETE CASCADE`), `compute_run` and `compute_task` (a `user_id` column, no foreign key; a run's tasks are deleted with it), `data_connect_search` (`user_id`, nullable);
  * run files in run storage (a few KB per demo run), and Funnel's own task records;
  * Hydra: login and consent sessions for the subject, which expire.

  Nothing deletes a user today.
* **The admin CLI** reaches the database and, since spec 0015, Kratos's admin API (read only today, `KratosAdmin`); the chart's policy admits it on Kratos's admin port. Admins run it with `kubectl exec deploy/refcloud-admin-cli -- refcloud …` (helm) or `uv run refcloud …` (native).
* **The researcher UI's pages** a journey goes through: `/registration`, `/login`, `/datasets`, `/compute-platforms`, `/passport` (the passport token), `/data-connect`, `/workflow-runs` and a run's page. The passport comes from a hidden OAuth flow to Hydra on every page load.
* **The chart has no test hooks.** Its `setup-predeploy` Job has a precedent for short-lived permissions: its ServiceAccount, Role and RoleBinding are hooks, deleted once the migrations have run.
* **Images:** core-api and the admin CLI build from the repo root (`/.dockerignore` is an allowlist); the others from their own directories. Every image builds on every push to `develop` with the lockstep tag (`push-docker-image-<app>.yml`), and helm mode builds each into minikube (`REFCLOUD_IMAGES` in `scripts/lib/common.sh`). A new image needs its ECR repository (the infra repo's Terraform).
* **Workflow conventions** (`.github/workflows/README.md`): SHA-pinned actions, no persisted checkout credentials, minimal permissions, a `detect-changes` job and a required job that's skipped (counted as passing) when nothing it checks changed.

## Decisions so far

Agreed 2026-12-01 (the user):

1. **All three layers in this spec,** even if it takes past the December go/no-go. The tasks are ordered so what helps the rollout lands first: unit tests in CI, then the journey image and its first journeys (minikube and staging), then the integration tests, then the rest of the battery.
2. **Journeys use Playwright Test, in TypeScript:** a browser for what researchers do in the UI, and API requests for the backend services (DRS, Data Connect, refget, WES, TES, service-info).
3. **The journey suite is its own Docker image,** run inside the cluster with `helm test`. It's built and pushed by CI like the other images, but the journeys don't run in CI: the user runs them during deployments. (First proposed as runnable from outside the cluster too; narrowed to `helm test` the same day, decision 13.)
4. **One profile, the full battery, everywhere, production included.** No standing test accounts: the suite creates its test users at the start (their email and password are known ahead of time and passed in) and deletes them at the end. Admin steps (approving, denying, revoking, deleting users) use cluster access for the run. Compute runs are the bundled `drs-checksum` workflow, which takes about 90 s.
5. **Test output never shows real users' data:** reports, traces, screenshots and logs only show the suite's own users. Admin output (e.g. `visa list-requests`) is filtered to them before anything is kept.
6. **Integration tests start their own dependencies with Testcontainers,** so they run the same way locally and in CI (Docker is the only requirement).
7. **CI layout:** new `test-<app>.yml` workflows, following the static-analysis pattern, with required `Test (<app>)` jobs.

## Proposed design (settled in the tasks)

* **Layout:** unit and integration tests live in each app (`apps/core-api/src/test`, `apps/admin-cli/tests`, `apps/researcher-ui` next to its code or in `__tests__`). The journey suite is a top-level `tests/journeys/` (the monorepo's planned cross-layer `tests/`), with its own `package.json`, Dockerfile and README.
* **Runners:**
  * core-api: TestNG; `./gradlew test` for unit tests, a separate `integrationTest` task (or TestNG group) for the Testcontainers tests;
  * admin-cli: pytest, with integration tests marked and run separately;
  * researcher-ui: Vitest with React Testing Library;
  * docs: its build (broken links fail it);
  * journeys: Playwright Test.
* **The journey battery** (each step in the browser unless it says API or admin):
  1. **Before:** delete leftovers from an interrupted run (admin, by email).
  2. **Register** the test researchers through the UI, and log in and out.
  3. **Request access** to 1000 Genomes and to the compute platform; **the admin** approves one researcher and denies the other; the UI shows each status.
  4. **The passport** (from `/passport`; its subject is the researcher's ID, and core-api checks their access requests on every call, Task 4 decision 4); **API:** DRS (a 1000 Genomes object: 200 for the approved researcher, 403 for the denied one), Data Connect (the dataset's tables), refget (the open conformance set), the service registry and service-info.
  5. **Compute:** submit `drs-checksum` through WES (API), follow it on its run page to completion, download `checksum-report.json`; submit a second run and cancel it from its page. The other researcher can't see either run (API: 403 or 404).
  6. **Revoke** (admin) the approved researcher's dataset visa: DRS answers 403, with the same passport.
  7. **Unauthenticated** requests are refused (API: 401).
  8. **After:** delete the test users (admin), and check they're gone (Kratos, and the refcloud's rows), even when a step failed.
* **Admin steps** run `kubectl exec deploy/refcloud-admin-cli -- refcloud …` with the test pod's ServiceAccount.
* **Running it:** `helm test <release>`: a test hook in the chart runs the image as a Pod, with the credentials from a Secret and a ServiceAccount allowed to exec into pods in the release namespace, existing only while the test runs. It reaches the refcloud through its public URL (on AWS, out through the cluster's outbound gateway and back in through the load balancer; in minikube, through the ingress, with the local certificate authority trusted). While building the suite: `npx playwright test` from `tests/journeys/` against local helm mode.
* **Reports:** a readable summary in the Pod's log (`helm test --logs`), with which step failed and why. The exit code says whether the battery passed. Traces and screenshots of failures are settled in Task 5 (the Pod's files go when it ends).

Agreed 2026-12-01 (the user, on the questions below):

8. **Credentials for `helm test`** (Question 3): a Secret the operator creates, never in values; local setup creates a local-only default, so `helm test` works out of the box in minikube.
9. **Deleting a user** (Question 6): `user delete` refuses while the user has active runs (the journey waits for its runs to end), then deletes the user and **as much lingering data as possible**.
10. **A deployment without compute** (Question 7): the compute steps are reported as skipped, with the reason.
11. **Coverage** (Question 8): reported, with no threshold that fails CI for now.
12. **The test mailbox** (Question 1): the user is creating it, and will say its address.
13. **`helm test` only** (Question 4): no `docker run` from outside the cluster, so no AWS CLI or mounted kubeconfig in the image. Admin steps always run as `kubectl exec deploy/refcloud-admin-cli -- refcloud …` with the test pod's own ServiceAccount. While building the suite, it can also run from the host against local helm mode (the host's `kubectl`, minikube context): the same code path, not a supported way to run it.
14. **The test pod may exec into any pod in the release namespace, only while the test runs** (Question 5, option A): its ServiceAccount, Role and RoleBinding are test hooks, created just before and deleted right after, like `setup-predeploy`'s. Only someone who can already run `helm` against the cluster can start it. (Option B, a StatefulSet with a fixed pod name, was declined: it would rename every documented `kubectl exec deploy/refcloud-admin-cli`.)
15. **The second test account** (Question 2): derived by plus-addressing (`…+denied@…`); the user only creates the mailbox, and the suite creates and deletes both refcloud accounts. The password passed in is the refcloud accounts', not the mailbox's.
16. **What deleting a user removes** (Question 6), agreed:

    | Data | Deleted | How |
    |-|-|-|
    | the Kratos identity | yes | admin CLI, Kratos's admin API (already allowed) |
    | refcloud rows: access requests, runs, tasks, saved searches | yes | admin CLI, in the database |
    | Hydra's login and consent sessions | yes | admin CLI, Hydra's admin API (a new network-policy rule admitting the admin CLI on Hydra's admin port) |
    | run files in run storage | yes | core-api deletes the files of runs whose rows are gone, in a periodic sweep (it already has storage access, so no new AWS permissions) |
    | Funnel's records of the runs' tasks | no | Funnel's API has no delete; they stay in its database |
17. **The journeys only use the deployment's public URL** (confirmed 2026-12-01, the user): every browser page and API request goes to `ga4gh.referenceCloud.baseURL`, the address researchers use, never to in-cluster Service addresses (e.g. `http://refcloud-api:8080`), even though some are reachable from the test pod. On AWS that means out through the cluster's outbound gateway, public DNS, and back in through the load balancer and the ingress (TLS, routing, and any WAF rules on the way). In minikube, which has no public DNS, the test pod maps the hostname to the ingress controller, so requests still cross the ingress. The only internal path is the admin steps' `kubectl exec`, as an admin's own commands are. This is a rule of the suite, not something the cluster enforces: on AWS the network policies admit the VPC's range (for the load balancer), which includes the test pod's address.

## Questions (to settle before the tasks that need them)

1. **The test accounts' email address** (Task 3 onward): the first example was a Gmail address. Does the team own that mailbox? If not, a domain the team controls, or one reserved for examples (`example.org`), is safer: once Kratos sends email (spec 0015, Future Directions), verification and recovery messages go to that address, and whoever owns the mailbox could reset the test account during a run. Recommended: a mailbox the team owns.
2. ~~How many test accounts~~: settled, plus-addressing (decision 15).
3. ~~Where the credentials come from~~: settled (decision 8).
4. ~~Cluster access from outside the cluster~~: settled, `helm test` only (decision 13).
5. ~~The in-cluster permissions~~: settled, exec into any pod in the release namespace while the test runs (decision 14).
6. ~~What deleting a user removes~~: settled (decisions 9 and 16).
7. ~~A deployment without compute~~: settled (decision 10).
8. ~~Coverage~~: settled (decision 11).

## Engineering Tasks

### Task 1: Unit tests in CI, and builds on pull requests

* **Workflows:** `test-core-api.yml`, `test-admin-cli.yml`, `test-researcher-ui.yml`, `test-docs.yml`, each with a `detect-changes` job and a required `Test (<app>)` job, following `.github/workflows/README.md`.
  * core-api: `./gradlew test`, with the test report uploaded;
  * researcher-ui and docs: their production builds (`next build`, the Docusaurus build), plus the UI's unit tests once Task 2 adds them;
  * admin-cli: its tests once Task 2 adds them.
* **The required checks** are a repository setting: the user adds the `Test (<app>)` jobs to branch protection.

**Decisions (Task 1):**

Agreed 2026-12-01 (the user):
1. **The test runners come in Task 1,** each with a small smoke test: pytest for the admin CLI, Vitest for the researcher UI. All four required checks are real from the first pull request; Task 2 adds the real tests.
2. **`./scripts/refcloud-test.sh`** runs every app's unit tests, or one app's (`./scripts/refcloud-test.sh core-api`), with each app's own toolchain (as native mode needs). Task 7 adds the integration tests (Docker).
3. **The defaults:**
   * triggers: pull requests and manual runs, no weekly schedule;
   * path filters: each app's directory and its workflow file; core-api's also `deploy/local/compute/connections.yml` (`ComputeConfigTest` reads it);
   * core-api: `./gradlew test`, its HTML report uploaded; CI's console shows the results only (the tests' own output stays in the report);
   * coverage (reported, no threshold): JaCoCo, pytest-cov, Vitest's; an HTML artifact each, and the total in the run's summary;
   * builds: `next build` (the UI reads its settings at runtime) and the docs' `npm run build` (fails on broken links);
   * branch protection: the user adds the `Test (<app>)` checks once the pull request's first run has reported them.

Built 2026-12-01:

4. **The workflows:** `test-core-api.yml`, `test-admin-cli.yml`, `test-researcher-ui.yml`, `test-docs.yml`, on pull requests and manual runs, with required jobs `Test (core-api)`, `Test (admin-cli)`, `Test (researcher-ui)` and `Test (docs)`. `.github/scripts/test-summary.py` (standard library) writes each run's test counts (JUnit XML) and line and branch coverage (JaCoCo or Cobertura XML) to its summary page, and never fails the step itself. Reports are uploaded for 7 days. actionlint and zizmor pass.
5. **core-api:** JaCoCo 0.8.16 (2026-10-26; Java 25 support), its report after every `test` (HTML and XML); `gradle.lockfile` gains JaCoCo's seven entries (Trivy clean). In CI the console shows only failures (full stack traces) and skips. Also fixed while there: `group` and `version` used Groovy's space syntax, deprecated for Gradle 10 (now `=`), so the build has no deprecation warnings. Today: 330 tests, 41.8% of lines, 47.1% of branches.
6. **admin-cli:** pytest 9.2.0 and pytest-cov 7.1.0 in the `dev` group. Of their dependencies, coverage and packaging were locked to releases at least two weeks old (7.17.3 and 26.3; the latest were 2 and 8 days old). `tests/test_cli_smoke.py`: every command group's `--help`, the curated datasets' validation, and `-d` refusing a non-curated ID (9 tests). `pyproject.toml`: pytest and coverage settings, Ruff's `S101` ignored for `tests/**`, Pyright checks `tests/`. CI writes its reports to `reports/` (git-ignored).
7. **researcher-ui:** Vitest 5.1.0 and `@vitest/coverage-v8` 5.1.0 (5.1.1 was 13 days old), installed with `npm install --before=2026-11-17`, so every new indirect package is also at least two weeks old. Five already-locked indirect packages moved to newer patch or minor releases (`postcss` 8.5.26 to 8.5.33, `nanoid`, `picomatch`, `@jridgewell/sourcemap-codec`, `@napi-rs/wasm-runtime`). `vitest.config.mts` (the `@/` alias, Node environment, v8 coverage), `npm test` and `npm run test:coverage`, `utils/passportVisa.test.ts` (3 tests). ESLint ignores `coverage/`; CI's JUnit report goes to `test-results/` (git-ignored). Prettier, ESLint, types, Semgrep and `next build` pass.
8. **`scripts/refcloud-test.sh`** (bash 3.2, shellcheck clean): runs what each workflow runs, checking for each toolchain (and `node_modules`) without installing anything. All four apps pass in about 30 s.
9. **Docs:** each app's `CLAUDE.md` "Testing" section (filled in) and `README.md` ("Tests"), the root `CLAUDE.md`'s Core Commands, and `.github/workflows/README.md` (the table, and the shared pattern now covering test workflows and naming what path filters must list).
10. **Found: a critical advisory published today, already in `develop`:** [GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m), command injection in `cross-spawn` below 7.1.0, **on Windows only**. `cross-spawn` 7.0.6 comes in through ESLint in both the researcher UI and the docs site, so neither can be exploited here (Linux CI, macOS, Alpine images), but both audits fail on it, for any pull request that touches them (this one included). Vitest added no findings (the UI's audit is identical with and without it). The fix, 7.1.0, was published 2026-11-28 by the same maintainer, with the same dependencies, and the advisory comes from the maintainer's own repository; it has no npm provenance attestation.
11. **Decided 2026-12-01 (the user): take the maintainer's fix now,** although it's under two weeks old, rather than allowlisting until it ages. `npm update cross-spawn` in the researcher UI and the docs site (a lockfile-only change: ESLint accepts `^7.0.6`) chose **7.1.2** (2026-11-29), not 7.1.0, and that's the right one: 7.1.1 fixed a second Windows-only injection that 7.1.0 still had ([GHSA-w3gc-668g-rf8f](https://github.com/advisories/GHSA-w3gc-668g-rf8f), high), and 7.1.2 fixed a Windows regression from 7.1.0 (batch files found in `PATH`, such as Gradle's, lost their own directory). 8.0.0 (a breaking rewrite) is outside ESLint's range. Nothing else in either lockfile changed. Both audits pass (the UI's leaves 9 moderate findings, below its threshold; the docs' only the allowlisted faker advisory), as do ESLint, the UI's tests and the docs build.
* **Docs:** each app's `CLAUDE.md` "Testing" section (filled in, not removed) and `README.md`; the root `CLAUDE.md`'s Core Commands; `.github/workflows/README.md`'s table.

### Task 2: Test runners and first tests for the admin CLI and the researcher UI

* **admin-cli (pytest):** the curated datasets' validation and status (with a stand-in database engine), the visa transitions, `list-requests`' identity lookup and its warnings (a stand-in Kratos client), `KratosAdmin` against a local HTTP server, the compute connections' validation, and the allowlist sources (with `git ls-remote` stubbed).
* **researcher-ui (Vitest, React Testing Library):** `utils/` (passport visas, workflow runs, the GA4GH proxy's path handling), the API routes that forward to core-api (the passport is passed on, paths are checked), and the workflow runs list and cancel dialog.
* Both run in their `test-<app>.yml`.

**Decisions (Task 2):**

Agreed 2026-12-01 (the user):
1. **Bugs the tests expose:** small ones are fixed in this task, with the test that catches them, and each is listed here. Larger ones go to Future Directions.

Built 2026-12-01:

2. **admin-cli: 134 tests** (from 9), never touching a database, Kratos or the network. `tests/conftest.py`'s `fake_database` fixture stands in for `DatabaseEngine` in the handler modules it's installed in.
   * `test_curated_datasets.py`: every status (including a table without objects, and an extra registered table), the onboard refusals and their messages, `curated list`'s table, and each validation rule;
   * `test_visa_status.py`: every allowed and refused transition, an unknown visa, no request, and a concurrent change;
   * `test_list_requests.py`: found, gone and unnamed users, one lookup per user, Kratos failing midway (no further calls), an invalid `KRATOS_ADMIN_URL`, the table, the filters, and no Kratos call without requests;
   * `test_kratos_admin.py`, against a local HTTP server: identities, optional names, 404, 500, non-JSON, no traits, the ID encoded into one path segment, a timeout, nothing listening, no proxy even when one is configured, and only `http`/`https` URLs;
   * `test_compute_connections.py`, `test_compute_limits.py` and `test_sources.py`: the connections file (and the shipped local one), per-user limits and their ceilings, GitHub URLs, pinning refs (lightweight and annotated tags, branches, short shas, git failing or missing), and TRS descriptors and requests.

   Coverage: 51% of lines overall (from 28%); the modules tested here 77–100%.
3. **researcher-ui: 67 tests** (from 3). New dev dependencies (installed with the two-week cutoff; no locked package changed; the audit still passes): `@testing-library/react` 16.3.3, `@testing-library/dom` 10.4.2, `@testing-library/user-event` 14.6.12, `jsdom` 31.0.1.
   * `utils/workflowRuns.test.ts`: states, `mergeRuns` (newest first, times compared as numbers, ties, holding back runs older than a platform's unloaded pages, several platforms with more, a failed platform, no submission time), durations, sizes, output links, `lastLines`;
   * `utils/api/ga4ghProxy.test.ts`: the passport forwarded (or anonymous), query parameters, errors passed through, 502 and 500, POST, streaming with core-api's headers, safe download names, `encodeSegments`;
   * `app/api/ga4gh/proxyRoutes.test.ts`: the runs list, cancel, logs, outputs and TES task routes through their handlers: what reaches core-api, and what's refused with 400 before it does;
   * `CancelRunButton.test.tsx` and `WorkflowRunsClient.test.tsx` (jsdom): the dialog (nothing sent before confirming, one POST, buttons disabled while sending, refusals, reopening), and the list (merged across platforms, unapproved platforms never asked, 20 per page, Load more, a failing or unreachable platform, no access, no runs, platforms fetched in the browser, and failing).

   Coverage: 11% of lines overall (most pages aren't covered by this task). Prettier, ESLint, types, Semgrep and `next build` pass.
4. **Bugs found and fixed, each pinned by a test:**
   * **admin-cli, per-user limits:** `--max-task-memory-gb nan` (or `sNaN`) crashed with a traceback (`InvalidOperation`: `Decimal` parses NaN, which can't be compared with zero), and `Infinity` was accepted (for `--monthly-core-hours`, whose connection ceiling can be unset, it would reach the database). Decimal limits must now be finite (`parse_limits`).
   * **admin-cli, allowlist sources:** `https://github.com/owner/..` (or `.`) was accepted as a repository; with a full commit sha (which skips `git ls-remote`) it made an allowlist entry whose workflow URL could never be fetched. `github_repository` refuses `.` and `..` names.
   * **admin-cli, TRS requests:** a server closing the connection mid-response escaped `_fetch_json` as a traceback (urllib doesn't wrap `getresponse()` errors in `URLError`), the same gap spec 0015 fixed in `KratosAdmin`. It now catches `OSError` and `http.client.HTTPException`.
   * **researcher-ui, file sizes:** `formatSize` chose the unit before rounding, so 999,600 bytes showed as "1000 kB" (not "1.0 MB") and 9,960 bytes as "10.0 kB" (not "10 kB").
5. **Docs:** both apps' `CLAUDE.md` testing sections describe the stand-ins and conventions (the `fake_database` fixture; component tests in jsdom with their mocks and the dialog methods; API routes tested through their handlers; tests that pin a fixed bug say so).

### Task 3: Deleting a user (admin CLI)

* **`refcloud user delete`** (by user ID, or by email, looked up in Kratos), for the journey's cleanup and for admins. It refuses while the user has active runs, then deletes (decision 16): the user's refcloud rows (one transaction), Hydra's sessions for the subject, then the Kratos identity, and says what it removed.
* `KratosAdmin` gains finding an identity by email and deleting an identity; a small Hydra admin client revokes the subject's login and consent sessions. The chart admits the admin CLI on Hydra's admin port (`network-policies.yaml` and its table; `HYDRA_ADMIN_URL` on the admin CLI Deployment).
* **core-api's run storage sweep:** periodically deletes the files of runs whose `compute_run` rows are gone (any storage: shared filesystem or S3).
* Unit and integration tests (the integration ones once Task 7 brings Testcontainers to the admin CLI, or here first).

**Decisions (Task 3):**

Agreed 2026-12-01 (the user):
1. **No such user is an error,** unless `--if-exists` is given, which makes it succeed with "nothing to delete" (the journey's cleanup of leftovers uses it). An admin's typo is noticed.
2. **The defaults:**
   * `user delete -u <user id>` or `--email <address>` (found through Kratos's admin API, an exact match on the login email); it asks first, `-y` skips it (like `dataset reset`);
   * it refuses while the user has a run that isn't finished, listing them (admins can't cancel a researcher's runs: they wait, at most the platform's maximum run duration);
   * the refcloud rows in one transaction, then Hydra's sessions, then the Kratos identity, last so an interrupted delete can be rerun by email. It stops at the first failure, saying what's done; a rerun is always safe (what's already gone counts as done). It says what it removed;
   * Hydra's subject is the Kratos identity ID (the UI's login route), so one ID covers both. `HYDRA_ADMIN_URL`: `http://127.0.0.1:4445` natively, `http://hydra:4445` in the chart, whose Hydra policy admits the admin CLI;
   * core-api's run-file sweep, every hour: `runs/<run id>/` directories or prefixes with no `compute_run` row and nothing changed for an hour (WES allocates a run's directory just before inserting its row, so a new run is never swept), checked against every connection's runs (two connections could share storage). Files it can't delete (root-owned task files in native mode on Linux) are logged, as `removeIntermediates` does.

Built 2026-12-01:

3. **`refcloud user delete`** (`handlers/user/delete.py`): as decision 2, with `--if-exists`. It prints what it removed (e.g. "2 access requests, 1 run (2 tasks), 1 saved search"), and ends by saying core-api deletes the run files within a couple of hours.
   * `DatabaseEngine`: `list_unfinished_runs` (any state outside core-api's `TERMINAL`), `count_user_rows` and `delete_user_rows` (one transaction: tasks, runs, saved searches, then `passport_user`, whose access requests go with it; a saved search's rows cascade).
   * **The Ory clients share `config/ory_admin.py`** (`http`/`https` only, no proxy, 5 s timeout, one exception per client for every failure). `KratosAdmin` gains `find_identity_by_email` (`GET /admin/identities?credentials_identifier=`) and `delete_identity` (204, or 404 when already gone); `config/hydra_admin.py`'s `HydraAdmin.revoke_sessions` deletes the subject's consent sessions (`all=true`) and login sessions.
   * `HYDRA_ADMIN_URL` (default `http://127.0.0.1:4445`; `http://hydra:4445` on the chart's admin CLI Deployment), and Hydra's network policy admits the admin CLI on 4445 (the policy's table and the helm README say so).
4. **Checked against the real APIs** (throwaway `oryd/kratos:v26.2.0` and `oryd/hydra:v26.2.0`, in memory, and a throwaway Postgres with the full schema; made-up users only):
   * Kratos's email lookup ignores case (it stores email identifiers lowercased): documented as "ignoring case", not "exact";
   * Hydra's revocations answer 204 even for a subject with no sessions (so a rerun is safe); Kratos's delete answers 204, then 404;
   * end to end: a user with 2 access requests, a finished run with 2 tasks and a saved search, deleted by email (in another case) with every row and the identity gone, and a second user untouched; "no such user" (1), `--if-exists` (0); a user with a running run refused, with nothing deleted.
   * Gotcha: Kratos wants `LOG_LEVEL=warning`, Hydra `warn`.
5. **core-api's sweep** (`compute/storage/OrphanedRunFilesSweeper`): `RunStorage` gains `listRuns` (each run's location, exactly as `allocate` gives it, and its newest modification) and `deleteRun` (only a run directly under the storage's `runs/`; on S3 the prefix with its trailing slash, so `runs/r1` never takes `runs/r10`). An undated S3 object counts as just modified. Settings `ga4gh.refcloud.compute.runs.orphan-sweep-interval` and `orphan-grace-period` (1 h each); `ComputeRunRepository.existsByRunDirectory`. A storage that can't be listed, or a run that can't be deleted, is logged and skipped. It also cleans up after `compute-platform delete` (its runs go with it) and a submission that failed between allocating a directory and inserting a row.
6. **Tests:** admin-cli 163 (from 134): `test_user_delete.py` (order of deletion, by email and ID, confirmation, no such user and `--if-exists`, unfinished runs, Kratos or Hydra failing partway, a rerun finishing the job, identity already gone, usage), `test_hydra_admin.py`, and Kratos's search and delete. core-api 344 (from 330): both storages' listing and deletion (including paging, times, refusing locations outside `runs/`), and the sweeper against both storage types (grace period, kept runs, shared storage, failures); `FakeS3Client` now keeps modification times. Coverage: core-api 42.6% of lines. core-api's static analysis, the chart's, Ruff and Pyright pass, and core-api starts with `ddl-auto=validate`.
7. **Found while checking: a core-api must only run against its own run storage's database.** Booted against the throwaway database with the local connections file (to check startup), the sweep would have treated the local native-mode runs as orphaned after its first hour; core-api was stopped at once (the local `runs/` was empty anyway). Recorded in core-api's `CLAUDE.md`, and Task 7's tests use a temporary connections file.
8. **Docs:** the admin CLI's `README.md` (User Commands, `HYDRA_ADMIN_URL`) and `CLAUDE.md`, core-api's `CLAUDE.md` (the sweep), the network policy table and helm README, and spec 0010 (what ships).

### Task 4: The journey suite's foundations, and the first journey

* `tests/journeys/`: Playwright Test (TypeScript), with lint, formatting, type checks, dependency audit and Semgrep like the UI's.
* **Configuration:** the target's base URL, the test credentials, the release namespace for `kubectl exec`, and whether to trust a local certificate authority.
* **Helpers:** the admin CLI runner, with output filtered to the test users; the passport from `/passport`; API clients for the GA4GH services.
* **The first journey:** before (leftovers), register, request 1000 Genomes, approve, DRS 200 with the passport, after (delete). Run from the host against local helm mode (decision 13).

**Decisions (Task 4):**

Agreed 2026-12-01 (the user):
1. **The test mailbox exists:** a Gmail account the team owns. The denied account is its plus-address (`<mailbox>+denied@…`, decision 15).
2. **The address isn't committed,** here or anywhere in the repository: it's public, and the mailbox is real. The suite reads the email and password from the environment (from the Secret in `helm test`). Local setup's default Secret (decision 8) uses a made-up `example.org` address, since no email is sent locally; the real address is only in the Secrets the user creates for staging and production.
3. **The user starts local helm mode** (`./scripts/refcloud-run-helm.sh`, whose tunnel needs their password) when the suite is ready to run.

Found 2026-12-01 (reading the researcher UI and core-api):

4. **Visas aren't in the passport:** Hydra's consent (`app/api/oauth/consent`) adds no visa claims, and core-api checks access against its database by the token's subject on every request (`GA4GHPassportTokenEvaluator`). So an approval or revocation takes effect on the next request, with the same passport. The battery (Proposed design) is corrected: it checks access, not the token's claims.

Built 2026-12-01:

5. **`tests/journeys/`:** Playwright Test 1.65.1 (TypeScript 6.0.2 for `tsc` and `typescript-eslint`, which needs `<6.1`), ESLint 10 with `eslint-plugin-playwright`, Prettier. Every tool at least two weeks old (picked by publish date: `npm view --before` ignores the cutoff), installed with `--before`; `cross-spawn` updated to 7.1.2 as in Task 1. The image (Task 5) will use Playwright's `v1.65.1` base.
   * `src/config.ts`: the environment only (`REFCLOUD_JOURNEY_BASE_URL`, `_EMAIL`, `_PASSWORD` required; `_NAMESPACE`, `_KUBE_CONTEXT`, `_IGNORE_TLS_ERRORS` optional). https only; ignoring TLS errors is refused unless the host is `*.localhost`; the namespace defaults to the pod's own inside the cluster.
   * `src/admin.ts`: `kubectl exec deploy/refcloud-admin-cli -- refcloud ...` with no shell, its output filtered to the suite's users (`onlyTestUsers`) before it's returned or put in an error; `deleteTestUser` (`user delete --email --if-exists -y`) and `setVisaRequest`.
   * `src/researcher.ts`: register (one screen), log in and out, a dataset's card, request access, expect a status, the passport from View Passport Token, its subject. `src/ga4gh.ts`: DRS, and the 1000 Genomes constants (its visa, the demo's DRS object).
   * `journeys/data-access.spec.ts`: leftovers deleted, register, request 1000 Genomes, DRS 403 with the passport, the admin approves, Approved on the card, DRS 200 with the same passport; `afterAll` deletes both test users and checks a second delete finds nothing.
   * `static-analysis-journey-tests.yml` (format, lint, types, audit, Semgrep; weekly too), the suite's `README.md` and `CLAUDE.md`, and the root `CLAUDE.md`.
6. **Found: Semgrep skipped the whole suite.** Its default ignore list skips every path under `tests/`, matched from the repository root, so a `.semgrepignore` in the suite doesn't help and scanning its directories scans nothing. The `semgrep` script names the suite's files instead (`find src journeys -name '*.ts'`, and the two config files): 7 files, no findings.
7. **Run against local helm mode** (the user's deployment, from the host, a made-up `example.org` account and a random password): passed (all seven steps, about 8 s). Leftovers and the users after the run were checked independently (`user delete --if-exists`: nothing to delete). With the last step broken on purpose, the run failed, and the users were still deleted.
8. **Found: a failure's trace held the test password,** in three files (the typed value, Kratos's registration request body, and the test's log), and the passport too. Playwright can't redact traces. So traces are kept only for a `*.localhost` deployment (`config.local`), whose password is a throwaway; staging and production keep only screenshots (password fields show as dots). See Future Directions.

### Task 5: The journey image, `helm test`, and staging

* **The image:** Playwright's base image (browsers included) and `kubectl`; built from `tests/journeys/`; `push-docker-image-journey-tests.yml` with the lockstep tag; added to `REFCLOUD_IMAGES` for minikube; hadolint and Trivy through `deploy/local`'s static analysis; a new ECR repository in the infra repo (shown first, applied by the user).
* **`helm test`:** a test hook Pod in the chart, its ServiceAccount, Role and RoleBinding (decision 14), the credentials Secret (decision 8; local setup creates a local-only default), reaching the refcloud through its public URL (in minikube, the ingress, with the local certificate authority trusted).
* **Reports:** how to keep a failure's traces and screenshots once the Pod ends (e.g. keeping the Pod until the next run, or printing them to the log).
* **Running it:** `helm test` in local helm mode, then on staging (the user runs the staging one).

**Decisions (Task 5):**

Agreed 2026-12-01 (the user):
1. **A failed run in the cluster leaves its log only:** `helm test --logs` prints Playwright's report (each step, which failed and why). Screenshots don't outlive the Pod; keeping them (e.g. in the environment's bucket) is a Future Direction.
2. **The defaults:** Playwright's official `v1.65.1` image, pinned by digest (about 2 GB, all browsers, amd64 and arm64, so CI's arm64 build needs no browser install under emulation), with a pinned, checksummed `kubectl`; `push-docker-image-journey-tests.yml` and helm mode's image list; the test Pod with its ServiceAccount, Role (exec into pods, and the reads `kubectl exec deploy/...` needs, in the release namespace) and RoleBinding as test hooks; in minikube the base URL's host mapped to the ingress controller, with the local certificate authority accepted (`*.localhost` only); a memory-backed `/dev/shm` and writable scratch space, with the chart's usual non-root security settings; the Secret `refcloud-journey-tests` (`email`, `password`), created local-only by setup if missing, and by the user (with the real mailbox) on staging and production; the ECR repository in the infra repo (shown first, applied by the user); the staging run's steps prepared for the user.

Checked 2026-12-01 (a throwaway chart in a throwaway namespace, Helm 4.3.1):

3. **Test hooks with `before-hook-creation,hook-succeeded,hook-failed`** (the ServiceAccount and Role) exist while the test Pod runs, and are deleted after it, whether it passed or failed; the Pod (`before-hook-creation` only) stays for its logs until the next run. So decision 14's "only while the test runs" holds, even after a failure.

Built 2026-12-01:

4. **The image** (`tests/journeys/Dockerfile`): Playwright's `v1.65.1-noble` (built 2026-11-13), pinned by its multi-architecture digest; `kubectl` 1.35.10 (2026-10-28; 1.35.11 was 6 days old) from `dl.k8s.io` with `ADD --checksum`, one stage per architecture (`kubectl-${TARGETARCH}`; hadolint's DL3006 ignored on that line, with the reason); `npm ci --omit=dev`, with `@playwright/test` moved to `dependencies`, so the image has only Playwright's three packages; user 10001, `HOME=/tmp`, Playwright's output in `/tmp/test-results` (`REFCLOUD_JOURNEY_OUTPUT_DIR`). Built in minikube (arm64) and checked: user, `kubectl` version, Playwright version, browser revision 1255 matching the package. `push-docker-image-journey-tests.yml`; `REFCLOUD_IMAGES`; `deploy/local`'s static analysis (and its workflow's path filter) cover the Dockerfile (hadolint, Trivy).
5. **The chart** (`templates/tests/journey-tests.yaml`): as decision 2. The Role is deployments get, pods get/list, pods/exec create (enough for `kubectl exec deploy/...`: no `get` on pods/exec needed). Trivy's KSV-0053 (pods/exec, HIGH) is ignored for that template only (`.trivyignore.yaml`, with the reason).
6. **Found: Chromium sends every `*.localhost` name to its own loopback**, whatever `/etc/hosts` says, so `hostAliases` alone can't point the browser at minikube's ingress. `--host-resolver-rules=MAP <host> <address>` does override it (checked: mapped to an unused address, the page never loads). So in minikube the chart passes the ingress controller's address (looked up at deploy time) twice: `hostAliases` for the suite's API requests (Node uses `/etc/hosts`), and `REFCLOUD_JOURNEY_RESOLVE_TO` for Chromium (refused for anything but `*.localhost`).
7. **Found: the helm static analysis scanned hooks as one file,** so path-scoped Trivy ignores couldn't apply to them. `write_hooks` now writes each hook to a file named after its template (helm's `# Source:` comments), and the scan uses the chart's `.trivyignore.yaml`. Seven hook templates; all checks pass.
8. **Setup** creates the local Secret `refcloud-journey-tests` if it's missing (`journey@example.org`, a random password), and `--reset` deletes it (`K8S_SECRETS`).
9. **`helm test` in local helm mode: passed** (about 9 s, twice; the second run replaced the first Pod). Afterwards the ServiceAccount, Role and RoleBinding were gone, the Pod kept for its logs, and no test users left.
10. **Found: minikube's Calico never renews its network plugin's token,** which lasts 24 hours from Calico's last start: the token that broke the user's `--down` (pods stuck terminating) had been issued when Calico was restarted during spec 0015, exactly a day before. Spec 0015's check only refused an expired token at deploy time, so a cluster could still break later the same day. **Fixed (agreed with the user):** the check also reads the token's expiry (`jwt_seconds_left`, its `exp` only) and restarts Calico when less than 12 hours are left (`CALICO_TOKEN_MIN_HOURS`), so a deploy always has at least half a day. Checked: a made-up token (an hour left, and no expiry), the real token (no restart), and with stubs: expiring and refused (real restarts, about 15 s), and still expiring after a restart (stops, with the error).
11. **Docs:** the helm README (Journey tests, Journey tests on AWS with the Secret's command, Troubleshooting), `deploy/helm/CLAUDE.md`, the suite's README, the root `CLAUDE.md`.

Agreed 2026-12-01 (the user):

12. **The ECR repository** `refcloud-journey-tests`: written in the infra repo (`iac/reference-cloud/variables.tf`: the repository, its CI push policy, and the policy's attachment to the reference cloud's CI role, as for `refcloud-setup`); the user applies it, then pushes this branch's images (temporarily adding the branch to the image workflows' triggers), creates staging's Secret, deploys the branch to staging and runs `helm test`.
13. **The Secret is a manual step on AWS, once per environment** (the user's question): locally `refcloud-setup.sh` creates it, but on staging and production neither the run script nor the setup Jobs can (a real mailbox, and a chosen password). Made prominent in the helm README (Secrets, Journey tests, Journey tests on AWS), the suite's README, `deploy/helm/CLAUDE.md`, and spec 0010's production Secrets step. **Also:** the Secret's keys are `optional` in the test Pod, so a missing Secret fails the run at once, naming the Secret and the docs, instead of the Pod never starting and `helm test` waiting out its timeout.
14. **Staging: passed 2026-12-01** (the user ran every step; I only wrote the commands). The user applied the ECR Terraform, pushed this branch's images (all eight, with the branch temporarily in the image workflows' triggers; the journey image reached the new repository), created staging's Secret with the team's test mailbox, upgraded staging to `v0.1.0-100-g8b2c95f` (`--set image.tag`, from the values repo's command), and ran `helm test --logs`: the journey passed in 19.5 s (the Pod's first run included pulling the image), through staging's public URL. Afterwards: only the finished Pod was left (the ServiceAccount, Role and RoleBinding gone), and `user delete --if-exists` found no test user (the journey's own check covered the denied account too). Still to do before the PR: remove the branch from the image workflows' triggers.

### Task 6: The full battery

* The rest of the battery (Proposed design): the denied researcher, compute (run, follow, download, cancel, isolation between users), revocation, unauthenticated requests, and Data Connect, refget, service-info.
* Cleanup that runs even when a step fails, and a check that nothing is left.
* Run in local helm mode and against staging.

**Decisions (Task 6):**

Agreed 2026-12-01 (the user):
1. **The second researcher is denied 1000 Genomes but approved for the compute platform** (in the compute journey), so "can't see the other's runs" checks ownership, not a missing visa.
2. **Independent journeys, one file each,** run one after another, each with its own users and cleanup: the data access journey (grown from Task 4) and a compute journey. A compute failure doesn't hide data-access results.
3. **The defaults:** the compute platform is the first on Browse Compute Platforms that's healthy and allowlists `drs-checksum` (skipped, with the reason, if none: decision 10); one run submitted through WES and followed on its page to Complete, its report downloaded from the page with its MD5 checked against DRS's; a second run cancelled from its page; both listed on View Workflow Runs; requests without a passport refused.

Built 2026-12-01:

4. **`journeys/data-access.spec.ts`** (12 steps): both register and request 1000 Genomes; DRS 403 for both before the admin decides; approve one, deny the other; Browse Datasets shows Approved and Denied; DRS 200 and 403; Data Connect (the approved one sees and reads the dataset's table; the denied one doesn't see it, and reading it is 404); open data without a passport (refget's conformance sequences found through Data Connect, then refget's metadata and a slice); the service registry lists DRS, refget and Data Connect, and every service-info answers with its type; without a passport DRS is 401 and Data Connect's table 404; log out and in, still Approved; revoked: DRS 403 with the same passport, and Revoked in the UI.
5. **`journeys/compute.spec.ts`** (13 steps): both register; the platform (locally Nextflow Demo (Kubernetes)) and its healthy WES service-info; requests (1000 Genomes and the platform; the platform); approvals; drs-checksum on the deployment's own DRS object through WES; followed on its page to Complete (21 s locally); the report from the page, its MD5 equal to DRS's; a second run cancelled from its page (Cancelled); both on View Workflow Runs; the other researcher's run list empty, the run 404, DRS 403; WES 401 without a passport.
6. **`src/journey.ts`:** the two researchers, the second one's browser context, and `cleanUpTestUsers`, which cancels the journey's unfinished runs and waits for them to end before deleting the users (user delete refuses a user with one). Checked by failing the compute journey right after submitting (the run still queued): the run was cancelled and the users deleted.
7. **Found while running (the API's answers, now asserted and documented in the suite's `CLAUDE.md`):**
   * a Data Connect table the caller can't read is 404, not 403, with or without a passport: deliberate, so restricted tables can't be discovered (`DataConnectTableService`);
   * Data Connect gives a bigint (refget's `length`) as a string, by its data model's type mapping;
   * the 1000 Genomes objects' DRS checksum is S3's ETag (the MD5 of a single-part upload), not an `md5` entry: the compute demo compares the first checksum the same way. `drsMd5` takes an `md5`, or else a single-part ETag, and fails clearly otherwise.
8. **Runs: passed locally,** from the host (each journey, then both together in about a minute) and inside the cluster with `helm test` (both in 53 s, after rebuilding the journey image in minikube under the release's tag: the redeploy had built it before the fixes above). No test users were left after any run, failed ones included.
9. **Staging: passed 2026-12-01** (`helm test` after the upgrade to this task's build, revision 14), run by the user: the compute journey in 2.0 min (on the AWS platform) and data access in 15.6 s, 2.6 min in all. The test's RBAC hooks were deleted afterwards and only the Completed pod was left. `user delete --if-exists` then found nothing to delete for either test account (the mailbox and its plus-address).

### Task 7: Integration tests

* **core-api (Testcontainers):** Postgres with the Liquibase changelog applied, and:
  * the `@DataJpaTest` repository tests deferred in spec 0008: keyset paging, quota sums, connection-wide counts, `findByConnectionAndStates`, the migrated visa queries, the visa "exactly one" constraint;
  * the `@WebMvcTest` controller tests deferred there: the passport and visa checks, the WES quick checks (disallowed workflows, `s3://` values), the concurrent-run, quota and DRS input-size refusals, output path containment, and the WES and TES error format;
  * the security chains end to end, with a local JWKS standing in for Hydra (the scratch check from spec 0008, kept).
* **admin-cli:** its database commands against Postgres with the changelog, and `list-requests` and `user delete` against a throwaway Kratos.
* They run in the `test-<app>.yml` workflows (Docker is available on GitHub's runners).
* **A test that boots core-api uses a temporary connections file** (and storage), never `deploy/local/compute/connections.yml`: against the test's database, the run-file sweep (Task 3) would treat the local runs' files as orphaned (Task 3, decision 7).

**Decisions (Task 7):**

Agreed 2026-12-01 (the user):
1. **core-api's integration tests are their own source set and Gradle task** (`src/integrationTest`, `./gradlew integrationTest`), so `./gradlew test` stays Docker-free.
2. **`./scripts/refcloud-test.sh` runs the integration tests by default,** checking that Docker is running; `--unit` skips them.
3. **The defaults:** the schema comes from the Liquibase image the migration image is built from (4.33.0), run by Testcontainers next to Postgres with the migration image's command, after creating `data_connect_reader` (Spring Boot's managed Liquibase 5 isn't used: its licence changed); core-api: `@DataJpaTest` repository tests, spec 0008's request checks, and the security chains end to end with a local JWKS and a temporary connections file, on TestNG; admin-cli: its database commands, and `list-requests` and `user delete` against in-memory Kratos and Hydra, marked `integration`; integration steps in `test-core-api.yml` and `test-admin-cli.yml`.

Decided while building:

4. **Request checks use the whole application, not `@WebMvcTest` slices.** WES's checks (the allowlist, `s3://` values, limits, quotas, DRS inputs) live in `WesRunService` and read the database, so a controller slice would mock exactly what's under test. `ApplicationIntegrationTest` (`@SpringBootTest` with MockMvc) boots it once, and every class shares the cached context. In it, the compute connection is the test one, under `build/` (its health check mocked to pass), and run preparation and the host process runner are mocks, so no engine, download or workflow copy runs. The schedulers wait an hour.

Built 2026-12-01:

5. **core-api: 32 tests in 5 classes, about 13 s locally including the containers.** Coverage is 31.5% of lines, reported only.
   * `ComputeRepositoriesIT` (7): run and task keyset paging, ties included; the task filters; the per-user and connection-wide core-hour sums; counts by state; `findByConnectionAndStates`; in-flight and waiting tasks; run tokens finding only active runs; `hasVisaAssertion`.
   * `VisaRepositoriesIT` (4): Data Connect visibility (a compute platform's visa grants no dataset access); a dataset's visa; the database refusing a visa that gates nothing, or both a dataset and a platform.
   * `SecurityChainsIT` (8): the public paths; DRS open and gated data; expired, forged, wrong-issuer and malformed passports (401); Data Connect's 401 in its own error format; the fallback chain; the Kratos webhook's basic auth; WES with and without approval; a run token refused on WES, DRS and (for no active run) TES; unknown platforms (404) and unhealthy ones (503 with `Retry-After`, and service-info saying `unhealthy`).
   * `WesRunsIT` (9): a run accepted and queued in the connection's storage, handed to preparation; every refusal with its status and message (the allowlist, workflow type, engine, engine parameters, attachments, `s3://` values, malformed parameters and tags, another host's DRS objects, an unreadable object, inputs over the limit, the concurrent-run limit, the monthly quota, a disabled platform); listing with paging and ownership; outputs only from inside `outputs/` (a symlink out is 404, `..` is refused by the firewall); logs; cancelling.
   * `TesTasksIT` (4): researchers read their tasks but can't create any; a run's token sees only its run's tasks, gets 403 on another platform, creates tasks only with files inside the run's directory, and doesn't work once the run has ended.
   * The support classes are in `testsupport/`: `TestDatabase`, `TestJwks`, `TestConnections`, `TestRows` and the two base classes. Images are pinned by digest.
   * `build.gradle` has the source set, the task and its coverage report (`build/reports/jacoco/integrationTest/`). It passes in the changelog's path and the connections file (under `build/`, set before the JVM starts). Checkstyle and SpotBugs skip the integration tests, as they do the unit tests, and `staticAnalysis` compiles them.
   * Testcontainers 2.0.5 comes from Spring Boot's BOM (`testcontainers-postgresql`). The lockfile is refreshed and the audit is clean.
6. **admin-cli: 6 tests in `tests/integration/`, about 8 s.**
   * Datasets: seed, then a curated dataset's init, onboard (with the S3 listing stubbed), the refusal to onboard it again, reset (access kept) and delete (cascades).
   * Compute platforms: an unknown connection and a limit above the connection's are refused; created disabled with its visa; a bundled allowlist entry (an unknown one refused); enable; a rename that renames the visa; delete, cascading to the allowlist and access requests.
   * Visa transitions: only the allowed ones succeed.
   * `list-requests`: names from Kratos, with a user Kratos doesn't know shown as unknown.
   * `user delete` by email, in any case: the user's rows, Hydra sessions and Kratos identity go, and nobody else's; a second delete fails, or says "nothing to delete" with `--if-exists`; a user with an unfinished run is refused, with nothing deleted.
   * The `services` fixture asserts that the CLI's config names the containers before any test runs, since the tests delete data.
   * `testcontainers` 4.15.0 is a dev dependency. `certifi` and `charset-normalizer` are locked at 2026.10.23 and 3.5.2, because the versions uv picked were under two weeks old. The audit is clean.
7. **CI:** `test-core-api.yml` and `test-admin-cli.yml` run the integration tests after the unit tests, even when a unit test failed, with their own summaries and uploaded reports. The admin CLI's path filter adds core-api's changelog and `deploy/local/ory/`. `static-analysis-core-api.yml` also compiles the integration tests. actionlint and zizmor are clean.
8. **`./scripts/refcloud-test.sh`** gained `--unit` and the Docker check, and runs `./gradlew --continue test integrationTest` (shellcheck clean). Checked both ways for core-api and the admin CLI.
9. **Found while building:**
   * **`WesRunController.hasAttachment` checked the request's own type** for a multipart request. Under MockMvc the controller gets Spring Security's wrapper around it, so an attachment went unnoticed and the run was accepted. Real Tomcat refused it (400, checked once against a real server), because there the DispatcherServlet's multipart request is outermost. It now looks through wrappers (`WebUtils.getNativeRequest`), so the wrapper order doesn't matter; `WesRunsIT` pins it.
   * **Test-writing gotchas,** in core-api's `CLAUDE.md`: MockMvc's `param()` adds a value rather than replacing one (Spring joins repeated values with commas), so two refusals first passed for the wrong reason. TestNG runs `dependsOnMethods` tests after every other class's.
   * A run token for another platform's TES is 403 (a valid token for the wrong platform), not 401. That is now asserted.
10. **Docs:** core-api's and the admin CLI's `README.md` and `CLAUDE.md` (running the tests, how the fixtures work), and the root `CLAUDE.md` (`--unit`, Docker).

### Task 8: Docs, the rollout, and checks

* **Docs:** a testing guide (what each layer covers and how to run it), the journey suite's README (running it in each place, its configuration, what it leaves behind), each app's testing sections, and the docs site if it describes development.
* **Spec 0010:** the journeys as a deployment step (after the production `helm upgrade`), with what to do if they fail.
* **Checks:** all workflows green on the pull request; the journeys pass with `helm test` in local helm mode and on staging, run by the user.

**Decisions (Task 8):**

Agreed 2026-12-01 (the user):
1. **The testing guide is `docs/TESTING.md`,** beside `CONTRIBUTING.md`, with one-line pointers from the root README, `CONTRIBUTING.md` and the docs index. The docs site is for researchers, so it has no testing page.
2. **In spec 0010, the journeys are a step of Task 6 (After deploying),** run once production's datasets are re-onboarded and the AWS compute platform is registered and enabled. They need both: the journeys use 1000 Genomes by its new ID, and the compute journey is skipped without a healthy platform that allowlists `drs-checksum`. They replace most of the manual browser checks. Kept by hand are what they don't cover: the Explore Data page, the compute nodes coming and going, and the platform's kill switch.
3. **If they fail in production:** read the report (`kubectl logs refcloud-journey-tests`), check that no test user was left (`refcloud user delete --email ... --if-exists -y` for both accounts), and run them once more, in case the failure was transient (e.g. compute nodes still starting). If they fail again, treat it as a real problem and decide on a rollback as spec 0010 says. A failure's screenshots stay in the finished pod, so only the log is available: retrieving them is a Future Direction.
4. **Final checks:** `helm test` once more in local helm mode, and on staging with the final commit's image tag (Task 7 changed core-api's `WesRunController`), run by the user; then the user removes this branch from the 8 `push-docker-image-*.yml` triggers and opens the pull request into `develop`.

Built 2026-12-01:

5. **`docs/TESTING.md`:** the three layers (what each checks, where it lives, when it runs), which layer a new test belongs in, running them locally (`./scripts/refcloud-test.sh`, `--unit`, and each app's commands and coverage reports), CI (`test-<app>.yml`, the required checks, summaries and artifacts), the journeys in each environment and what to do when one fails, and the conventions (made-up identities only, comments on tests that pin fixed bugs, integration tests on throwaway containers). Pointers to it from the root README, `docs/CONTRIBUTING.md` and `docs/README.md`.
6. **The journey suite's `README.md`:** the staging and production `helm test` command, the timings on AWS, `REFCLOUD_JOURNEY_RESOLVE_TO` and `REFCLOUD_JOURNEY_OUTPUT_DIR` (set by the chart), and "When a journey fails". `deploy/helm/README.md`: the AWS timing, and `helm test --timeout 20m` (from 15m, as on staging).
7. **Spec 0010, Task 6:** the compute platform is registered first, then the journey tests (`helm test`, with what they cover and the four steps for a failure). They replace the manual browser checks and the demo run. By hand: the Explore Data page, the run's files under its own prefix (soon after the journeys, before the sweep), the compute nodes coming and going, and the kill switch.
8. **Final check, local helm mode: passed 2026-12-01** on this task's commit (`v0.1.0-103-g44b2ee2`, clean tree): compute in 34.8 s and data access in 6.9 s, 50.7 s in all. The RBAC hooks were deleted and only the Completed pod was left. The suite's own cleanup check (a second delete finds nothing) passed for both test users.
9. **Final check, staging: passed 2026-12-01** (`helm test` after the upgrade to this task's build, revision 16), run by the user: compute in 2.5 min (on the AWS platform) and data access in 15.3 s, 3.2 min in all. Only the Completed pod was left, and `user delete --if-exists` found nothing to delete for either test account.
10. **Found by CI on the push: new advisories in the docs dev server's dependencies** (`Static Analysis (docs)`: 1 critical, 9 high). All come through `webpack-dev-server` (used by `docusaurus start`, never the static site).
    * Fixed within the two-week package age rule: `http-proxy-middleware` 2.0.10 to 2.0.12, `ws` 8.21.2 to 8.23.0 (and 7.5.13 to 7.5.14), and `websocket-driver` overridden from 0.7.5 to 0.8.0 (with `websocket-extensions` 0.2.0). `websocket-driver` comes in through `sockjs`, which asks for `^0.7.4`; 0.8.0 has the same dependencies, and faye-websocket's own latest release requires it.
    * Allowlisted until then, as the user decided: `websocket-driver`'s two remaining advisories (GHSA-7487-9gcw-9w8w, GHSA-v674-7268-hvqh) are fixed in 0.8.1, which is under two weeks old until 2026-12-10. Docusaurus leaves the dev server on its default `ws` transport, so `sockjs` is never loaded.
    * **Revised 2026-12-09 (the docs refresh, PR #74):** three more `websocket-driver` advisories appeared (GHSA-j7r2-xppq-m353, GHSA-mxfr-rg9v-vp3c, GHSA-pgmr-8h6h-x8vv), fixed in 0.8.2 (2026-11-28) and 0.8.3 (2026-12-01), and allowlisted for the same reason. **After 2026-12-15:** set the override to 0.8.3 (`npm install --before=<two weeks ago>`) and remove all five entries from `audit-ci.jsonc`.
    * The docs build and all its static analysis pass. The researcher UI's audit has only moderate advisories, below its threshold, and the journey suite has none.

## Future Directions

* **Tests for the scripts and the setup image** (e.g. with bats), beyond shellcheck.
* **Traces on staging and production** (Task 4, decision 8): Playwright traces record the test password and the passport, so they're kept only locally. Redacting them after a run (rewriting the trace's files without the password and tokens) would let staging and production keep them too, if their screenshots aren't enough to debug failures.
* **Journeys in CI,** on an ephemeral minikube on a runner (30–45 minutes): nightly, or before merging into `main`.
* **A failed journey's screenshots from the cluster** (Task 8, decision 3): `helm test` keeps them in the finished pod's `emptyDir`, which nothing can read, so staging and production keep only the log. The test could print where each failure's screenshot is and upload them (e.g. to the run's S3 bucket), or keep the pod running briefly after a failure for `kubectl cp`.
* **Journeys from outside the cluster** (decision 13): `docker run` from another network, to test networking or a WAF on the way in. On EKS, `kubectl` in the container needs the operator's AWS session (the AWS CLI in the image, the kubeconfig and `~/.aws` mounted read-only).
