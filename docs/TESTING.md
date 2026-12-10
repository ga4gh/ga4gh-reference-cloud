# GA4GH Reference Cloud: Testing

The refcloud is tested in three layers - **Unit**, **Integration**, and **Journey**.

| Layer | What it checks | Where | When it runs |
|-|-|-|-|
| **Unit** | Each app's code on its own, with stand-ins for databases, Ory and other services | `apps/core-api/src/test`, `apps/admin-cli/tests`, the researcher UI's `*.test.ts(x)` | On every pull request (CI), and locally |
| **Integration** | core-api and the admin CLI against real services in Docker: Postgres with the production schema, and Kratos and Hydra | `apps/core-api/src/integrationTest`, `apps/admin-cli/tests/integration` | On every pull request (CI), and locally (needs Docker) |
| **Journey** | A live deployment end to end, as researchers (a browser and the GA4GH APIs) and an admin (the admin CLI) | [`tests/journeys`](../tests/journeys/README.md) | With `helm test`, during deployments: local helm mode, staging and production. Not in CI |

The docs site has no tests of its own: its production build fails on a broken link, so CI builds it.

## Which layer a test belongs in

* **Unit:** function logic, edge cases, messages, component renders, etc.
* **Integration:** whatever depends on a real service's behaviour. Examples are SQL against the real schema (constraints, cascades, enums, keyset paging), core-api's security chains and a request's whole path through core-api, and the admin CLI's calls to Kratos's and Hydra's admin APIs.
* **Journey:** what a researcher or an admin does across apps, and how a deployment is wired up: the ingress, TLS, Ory's flows, the admin CLI's access, compute. A journey runs against a real deployment.

## Running the tests locally

From the repo root, `./scripts/refcloud-test.sh` runs every app's unit and integration tests, as CI does, with each app's own toolchain (a JDK, uv, Node and npm) and Docker for the integration tests. It checks for them but never installs them.

```sh
./scripts/refcloud-test.sh                       # every app, unit and integration tests
./scripts/refcloud-test.sh core-api admin-cli    # unit and integration tests for the specified app(s)
./scripts/refcloud-test.sh --unit                # skip the integration tests (no Docker needed)
```

Each app's own commands:

| App | Unit tests | Integration tests | Coverage reports |
|-|-|-|-|
| core-api | `./gradlew test` | `./gradlew integrationTest` | `build/reports/jacoco/test/html/`, `build/reports/jacoco/integrationTest/html/` |
| admin-cli | `uv run pytest` | `uv run pytest -m integration` | `htmlcov/` (with `--cov --cov-report=html`) |
| researcher-ui | `npm test` | | `coverage/` (with `npm run test:coverage`) |
| docs | `npm run build` (fails on a broken link) | | |

More detail is in each app's `README.md` and `CLAUDE.md`. Coverage is reported with no threshold.

The integration tests start their own throwaway containers through Testcontainers:
* Postgres, migrated with core-api's changelog by the Liquibase image that the migration Job uses;
* for the admin CLI, Kratos and Hydra in memory, with the local configs.

They never touch the local refcloud's database, Ory or run storage, so they're safe while native or helm mode runs. core-api's tests boot core-api with their own compute connections file under `build/`.

## In CI

Each app has a `test-<app>.yml` workflow that runs on pull requests that change the app (and on manual runs), with a required check named `Test (<app>)`. A check is skipped, which counts as passing, when its app didn't change. The workflows run the unit tests and then the integration tests, and the integration tests run even when a unit test failed, so one run reports both. Each run's summary shows the test counts and coverage, and its reports are uploaded as an artifact for 7 days.

## Journey tests

The journeys register test researchers through the researcher UI and have the admin approve, deny and revoke their requests. The researchers then call multiple GA4GH APIs (DRS, Data Connect, refget, WES, etc.) with their passport, and a compute workflow is run, followed, downloaded and cancelled. At the end, even after a failure, the researchers are deleted. They reach the deployment only through its public URL, and their output only ever shows their own test users. The [suite's README](../tests/journeys/README.md) describes the journeys, their configuration and what a run leaves behind.

* **Local helm mode:**
  * run via `helm --kube-context minikube test refcloud --logs`, while `minikube tunnel` runs.
  * Setup creates the test account's Secret with a made-up address. A run takes about a minute.
* **Staging and production:**
  * run via `helm test ga4gh-reference-cloud --logs --timeout 20m` (with the environment's `--kube-context` and `--namespace`) after each `helm upgrade`. They're a Helm test hook, so `helm upgrade` never runs them on its own
  * `--logs` prints the report when the run ends. To watch it live, run `kubectl logs -f refcloud-journey-tests` once the test pod is `Running`
  * Requires the k8s secret `refcloud-journey-tests` to be present in the k8s cluster & namespace. The secret must hold the email address that will be used to login to the refcloud instance, as well as the password they will use for login to the refcloud. It must be created manually once per environment via the following command:
    * `kubectl create secret generic refcloud-journey-tests --from-literal=email={email} --from-literal=password={password}`
  * A run takes about three minutes.

**If a journey fails**, the report is in `kubectl logs refcloud-journey-tests`. Check that no test user was left with `kubectl exec deploy/refcloud-admin-cli -- refcloud user delete --email <the account> --if-exists -y`, for the account and its `+denied` plus-address, then run it once more in case the failure was transient. If it fails again, it's a real problem. Screenshots of a failure can only be kept by a run from a developer's machine (`test-results/`), so on staging and production there's only the log.

## Conventions

* Every identity in a test is made up (`example.org` addresses). Never use a real account, and never put a real account's email or password in the repo, a log or a report. The journeys' staging and production account lives only in its Secret.
* A test that pins a fixed bug says so in a comment: what used to happen, and the spec.
* Integration tests use throwaway containers and temporary storage only, never the local refcloud's.
* Unit tests stay free of Docker and the network.
