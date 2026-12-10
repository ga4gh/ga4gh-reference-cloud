# GA4GH Reference Cloud: Journey Tests

Journey tests drive a live refcloud the way researchers and an admin do: a browser for the researcher ([Playwright](https://playwright.dev)), the GA4GH APIs called directly with the researcher's passport, and the admin CLI for the admin's steps. They run against any helm deployment (local helm mode, staging, production), during deployments, not in CI ([spec 0016](../../claude/specs/archive/0016-add-testing-framework.md)).

**The journeys** (`journeys/`, run one after another, each with its own test users):

| Journey | What it checks |
|-|-|
| Data access (`data-access.spec.ts`) | Two researchers request 1000 Genomes; the admin approves one and denies the other. DRS and Data Connect grant or refuse each, with the same passport throughout. Open data (refget's conformance sequences, found through Data Connect) needs no passport; the service registry lists the services, and each answers its service-info. Gated data refuses requests without a passport. The approved researcher logs out and in, then loses access when the admin revokes it |
| Compute (`compute.spec.ts`) | On the first healthy platform that allowlists `drs-checksum`: a researcher with access to 1000 Genomes and the platform submits the workflow through WES, follows it on its run page to Complete, and downloads its report, whose MD5 must match DRS's. A second run is cancelled from its page; both appear on View Workflow Runs. Another researcher, with access to the platform only, sees neither run and can't read the object. WES refuses requests without a passport. Skipped, saying why, when no platform qualifies |

**What a run does to the deployment:** each journey registers its test researchers at the start, and deletes them at the end with `refcloud user delete`, even when a step fails (and before it starts, in case an earlier run was interrupted). A compute journey's runs are cancelled and awaited first, since a user with an unfinished run can't be deleted, and their files go with core-api's next sweep. On AWS, the compute journey costs one short run (the demo takes about 90 s) and one cancelled run. Nothing else is changed. A whole run takes about a minute locally, and about three minutes on AWS, where the compute run waits for compute nodes.

**What it never does:** it uses only the deployment's public URL, like any researcher (never in-cluster addresses), and its output only ever shows its own test users: the admin CLI's output is filtered to them before anything is kept.

## Configuration

Every setting comes from the environment. Nothing has a default that could point at a real deployment or hold a real account.

| Variable | Meaning |
|-|-|
| `REFCLOUD_JOURNEY_BASE_URL` | The deployment's public URL, e.g. `https://refcloud.ga4gh.localhost` (https only) |
| `REFCLOUD_JOURNEY_EMAIL` | The test researcher's email. The denied researcher is its plus-address (`name+denied@domain`), the same mailbox. Locally, any made-up `example.org` address works (no email is sent); on staging and production, the team's test mailbox (never committed) |
| `REFCLOUD_JOURNEY_PASSWORD` | The test researchers' password, as they register with it (Kratos's password rules apply). Not the mailbox's own password |
| `REFCLOUD_JOURNEY_NAMESPACE` | The release's namespace, where the admin CLI pod runs (default: the pod's own namespace inside the cluster, otherwise `default`) |
| `REFCLOUD_JOURNEY_KUBE_CONTEXT` | A kubectl context, when running from a developer's machine (e.g. `minikube`) |
| `REFCLOUD_JOURNEY_IGNORE_TLS_ERRORS` | `1` to accept a local certificate authority's certificates. Refused for anything but a `*.localhost` deployment |
| `REFCLOUD_JOURNEY_RESOLVE_TO` | An IP address the browser sends the deployment's host to. Only for a `*.localhost` deployment, whose name Chromium would otherwise resolve to its own loopback; the chart sets it in local helm mode, to the ingress controller's address |
| `REFCLOUD_JOURNEY_OUTPUT_DIR` | Where failures' screenshots (and local traces) go (default `test-results`); the chart points it at the Pod's scratch volume |

## Run

The admin steps run `kubectl exec deploy/refcloud-admin-cli -- refcloud ...`, so the run needs access to the cluster: inside it, the test pod's ServiceAccount; from a developer's machine, kubectl's own.

**Inside the cluster, with `helm test`** (how deployments run it): the chart's test hook runs this image as a Pod, with the account from the Secret `refcloud-journey-tests`. Locally, setup creates that Secret. **On staging and production it's a manual step, once per environment:** the operator creates it with the team's test mailbox and the password, before the first `helm test` (see `deploy/helm/README.md`, Journey tests on AWS):

```sh
helm --kube-context minikube test refcloud --logs                                          # local helm mode
helm --kube-context <context> -n <namespace> test <release> --logs --timeout 20m           # staging, production
```

In production, run it as [spec 0010](../../claude/specs/active/0010-production-rollout.md) says: once the datasets are onboarded and the compute platform is enabled.

**From a developer's machine, against local helm mode** (while building the suite) (start it with `./scripts/refcloud-run-helm.sh`), from `tests/journeys/`:

```sh
npm ci
npx playwright install chromium   # once: Playwright's browser
REFCLOUD_JOURNEY_BASE_URL=https://refcloud.ga4gh.localhost \
REFCLOUD_JOURNEY_EMAIL=journey@example.org \
REFCLOUD_JOURNEY_PASSWORD='<any password Kratos accepts>' \
REFCLOUD_JOURNEY_KUBE_CONTEXT=minikube \
REFCLOUD_JOURNEY_IGNORE_TLS_ERRORS=1 \
npx playwright test
```

A failed step keeps a screenshot in `test-results/`, and, against a local `*.localhost` deployment only, its trace (`npx playwright show-trace <trace.zip>`). A trace records what's typed and sent, the test password and passport included, and can't be redacted, so it's never kept for staging or production.

## When a journey fails

1. **Read the report:** `helm test --logs` prints it, and `kubectl logs refcloud-journey-tests` shows the last run's report until the next run. Each failure names its step and what was expected. In the cluster, screenshots stay in the finished Pod, which nothing can read, so the log is all there is; to see a failure's screenshots, run the suite from a developer's machine against local helm mode.
2. **Check no test user was left** (the cleanup runs even after a failure, but an interrupted Pod can't): `kubectl exec deploy/refcloud-admin-cli -- refcloud user delete --email <the account> --if-exists -y`, for the account and its `+denied` plus-address. Each says "nothing to delete" when the cleanup worked.
3. **Run it once more,** in case the failure was transient (e.g. compute nodes still starting). A failure that repeats is a real problem in the deployment, or a change the journey needs.

## Static Analysis

Run before opening a PR:

| Check | Command |
|-|-|
| Formatting ([Prettier](https://prettier.io)) | `npm run format:check` |
| Linting ([ESLint](https://eslint.org), with `eslint-plugin-playwright`) | `npm run lint` |
| Type checking | `npm run typecheck` |
| Dependency vulnerabilities (high and above) | `npm run audit:deps` |
| Security rules ([Semgrep](https://semgrep.dev), via `uvx`) | `npm run semgrep` |

To fix formatting and auto-fixable lint errors: `npm run format && npm run lint:fix`
