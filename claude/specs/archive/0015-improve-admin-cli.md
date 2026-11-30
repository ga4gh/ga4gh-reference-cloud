# Feature Spec: Admin CLI improvements: who asked for access, and curated datasets

**Branch:** `ja-iss-68-cli-improvements`

**Linked GitHub Issue:** [Issue 68](https://github.com/ga4gh/ga4gh-reference-cloud/issues/68)

## Objective

Two small changes to the admin CLI (`apps/admin-cli`), for the year-end production update ([spec 0010](../active/0010-production-rollout.md)):

1. **`refcloud visa list-requests` shows who asked:** each requester's email, first name and last name, next to their user ID. Today admins see only the user ID, which doesn't say who someone is.
2. **The datasets GA4GH curates get a command group of their own,** with a new command listing them and their state in the database. Admins will later create and manage their own datasets, so the curated ones' commands make room for those.

**Done when:**

* `refcloud visa list-requests` shows each requester's email, first name and last name, looked up in Kratos, and still works (showing the user as unknown, with a warning) when Kratos can't be reached or an identity no longer exists;
* `refcloud dataset curated list` lists the curated datasets (1000 Genomes, the Refget conformance set) with each one's state: not initialized, initialized, onboarding incomplete, or onboarded;
* `refcloud dataset curated init` and `refcloud dataset curated onboard` replace `dataset init` and `dataset onboard`, and every caller, README and spec uses the new names;
* this works in local native and helm modes, and the static analysis passes.

**Out of scope:**

* **Personal details in `visa approve`, `deny` and `revoke`** (decided 2026-11-30, the user). Changing a request's status takes the user ID, which is globally unique; `list-requests` is where admins find it.
* **Admin-created datasets** (`dataset create` and the like): a later spec. See Future Directions.
* `dataset reset` and `dataset delete` stay as they are.

## Context

**Found 2026-11-30** (reading the admin CLI, the chart and spec 0008):

* **Spec 0008 already sketched the lookup** (Future Directions, "Show who a user is in the admin CLI's visa commands", asked 2026-11-13):
  * the user ID is the Kratos identity ID (the researcher UI sets the passport's `sub` to it);
  * Kratos identities have `email` (required) and `name.first` and `name.last` (optional), per `deploy/local/ory/kratos/identity.schema.json`;
  * Kratos's admin API: `GET /admin/identities/{id}`.
* **The admin CLI shows user IDs only, by design:** `apps/admin-cli/CLAUDE.md` says "Users are shown by user ID only, never by personal details" (spec 0008, Task 2). This spec reverses that for `list-requests`.
* **Reaching Kratos's admin API:**
  * native mode: Docker Compose publishes it on `127.0.0.1:4434` (Kratos v26.2.0);
  * helm mode: the in-cluster Service, `http://kratos:4434` (Kratos's own config uses that URL). The ingress never routes to it, and the network policies let nothing reach it today (`deploy/helm/charts/app/templates/common/network-policies.yaml`: "the admin API (4434) has no rule");
  * the admin CLI pod (`templates/apps/admin-cli/`) already holds core-api's database credentials, and its outgoing traffic isn't restricted.
* **The admin CLI has no HTTP client dependency** (boto3, click, psycopg, pyyaml, sqlalchemy).
* **Dataset state is visible in the database:**
  * `dataset init` writes the `dataset` row (with its visa and tags);
  * `dataset onboard` loads DRS objects, committing each insert, then registers the dataset's Data Connect tables **only after every object is loaded**;
  * `dataset reset` deletes the objects and the Data Connect tables.

  So objects without Data Connect tables means onboarding is running or failed. The database can't tell those two apart.
* **Onboarding isn't idempotent:** re-running it hits duplicate keys (admin CLI `CLAUDE.md`, Guardrails); the recovery is `reset`, then `onboard`.
* **Callers of the old names:**
  * `scripts/lib/common.sh` (setup runs `dataset init` and `dataset onboard`, and its "already exists" message names them);
  * `deploy/helm/README.md` (two places);
  * `apps/admin-cli/README.md` and `CLAUDE.md`;
  * `dataset reset`'s closing message ("run 'dataset onboard'");
  * spec 0010's production steps (re-onboarding both datasets).

  The docs site doesn't mention them.

## Decisions so far

Agreed 2026-11-30 (the user):

1. **The old names are removed outright,** with no aliases. Every caller is in this repo, and production gets the new image in one update.
2. **The personal details appear in `list-requests` only** (see Out of scope).
3. **This is spec 0015;** the testing framework and CI (milestones item 5) moves to 0016.
4. **Command shape:** a click subgroup, `refcloud dataset curated list|init|onboard`, rather than the issue's `list-curated`, `init-curated` and `onboard-curated`. It mirrors `compute-platform allowlist add|list|remove`, keeps `refcloud dataset --help` to `curated`, `reset` and `delete`, and leaves `dataset list`, `dataset create` and the like free for admin-created datasets.
5. **`reset` and `delete` stay at the `dataset` level,** not in `curated`: they act on any dataset row by ID, and admin-created datasets will need them too. Only `reset`'s closing hint is curated-specific: for a curated dataset, it names `dataset curated onboard`.

## Engineering Tasks

### Task 1: The curated datasets group

* **The commands:**
  * `refcloud dataset curated list`: each curated dataset's ID, name, visa (or none), state, DRS object count, and Data Connect tables (registered of configured);
  * `refcloud dataset curated init -d <id>` and `refcloud dataset curated onboard -d <id>`: today's `dataset init` and `dataset onboard`, moved.
* **The states:**

  | State | In the database |
  |-|-|
  | not initialized | no `dataset` row |
  | initialized | the row, with no DRS objects and no Data Connect tables |
  | onboarding incomplete | DRS objects, without all its Data Connect tables (running or failed) |
  | onboarded | all its configured Data Connect tables |
* **The code:** `SUPPORTED_DATASETS` becomes `CURATED_DATASETS`.
* **The callers and docs:** update everything listed in Context, including spec 0010's re-onboarding step.

**Decisions (Task 1):**

Agreed 2026-11-30 (the user):
1. **`-d` accepts only the curated IDs** (a click choice). `refcloud dataset curated list` is where admins find them.
2. **`curated onboard` refuses a partially or fully onboarded dataset,** pointing to `dataset reset`.
3. **`curated list` works without `seed`.**

Built 2026-11-30:

4. **The code:**
   * `handlers/dataset/curated/`: `__init__.py` holds the status (`curated_dataset_status()`, the four status names) and the configuration guard that `init` and `onboard` each had a copy of; `list.py` is new; `init.py` and `onboard.py` moved there from `handlers/dataset/`.
   * `DatabaseEngine`: `count_drs_objects()` and `get_data_connect_table_types()`.
   * `SUPPORTED_DATASETS` is now `CURATED_DATASETS`, and `validate_supported_datasets()` is `validate_curated_datasets()`. The validation also requires at least one Data Connect table per dataset, since the tables mark a dataset as onboarded.
   * Messages: `curated init` and `dataset reset` (for a curated dataset) name the next command; `curated onboard` ends with a "done" line; `dataset delete`'s "successfully dataset" now reads "successfully deleted dataset". The `curated` commands' help texts are the user's wording (2026-11-30): "Manage pre-configured datasets curated by GA4GH", "List available curated datasets", "Initialize a curated dataset in the database", "Load data for an initialized curated dataset".
5. **The status list** (`curated list`): DATASET ID, NAME, VISA ID ("none" for the Refget set), STATUS, DRS OBJECTS, and DATA CONNECT TABLES (registered of configured, e.g. `1/2`). It's about 180 characters wide, like `compute-platform list`.
6. **`curated onboard`'s refusals:**
   * not initialized: run `curated init` first;
   * onboarded: run `dataset reset` first;
   * partially onboarded: still running, or failed; if it isn't running, `dataset reset`, then onboard again.
7. **Callers and docs:** `scripts/lib/common.sh`, `deploy/helm/README.md`, the admin CLI's `README.md` (a status table; the curated datasets table moved from the visa section into the datasets section) and `CLAUDE.md`, the seed command's help, and spec 0010's re-onboarding step (which now also checks `curated list`). No old names remain outside the archived specs.
8. **Checked** against a throwaway Postgres (`postgres:18-alpine` on port 55432, the full Liquibase changelog), never the local refcloud database:
   * help output; the old `dataset init` and `dataset onboard` are gone; an unknown `-d` is refused with the valid IDs;
   * `curated list` before `seed`; `init` and `onboard` refused before `seed`;
   * the Refget conformance set through every status: initialized, onboarded (4 objects, `2/2`, onboarded for real from public S3 in about a second), a second onboard refused, partially onboarded (one Data Connect table deleted in the throwaway database) and refused, `reset` back to initialized, onboarded again;
   * onboarding 1000 Genomes before `init` refused;
   * the validation rule, and `delete`.

   Ruff, Pyright and `deploy/local`'s static analysis pass. Nothing shellchecks `scripts/`; `bash -n` passes on `common.sh`.

### Task 2: Who asked, in `visa list-requests`

* **The columns:** USER ID, EMAIL, FIRST NAME, LAST NAME, then the visa, status and time as today.
* **The lookup:** Kratos's admin API, `GET /admin/identities/{id}`, once per distinct user, with a short timeout.
  * An identity that's gone (404): the user is shown as unknown, and the table is followed by a warning.
  * Kratos unreachable: one warning, every user shown as unknown, no further calls; the command still lists the requests.
* **A new setting, `KRATOS_ADMIN_URL`:** `http://127.0.0.1:4434` by default (native mode); `http://kratos:4434` on the chart's admin-cli Deployment.
* **The network policy:** Kratos's admin port (4434) accepts the admin CLI pod, and only it. Update the policy file's summary table.
* **Personal details** appear only in the admin's terminal: never logged, written to files, or kept.
* **The docs:** the admin CLI's `README.md` and `CLAUDE.md` (reversing "users are shown by user ID only"), the policy table, spec 0010's notes (a chart change, no values change), and the docs site's access page if it describes the list's columns.

**Decisions (Task 2):**

Agreed 2026-11-30 (the user):
1. **The HTTP client is Python's standard library** (`urllib.request`, refusing URLs that aren't `http` or `https`, as Ruff's Bandit rule S310 asks). No new dependency.
2. **Separate first and last name columns,** beside one another.

Built 2026-11-30:

3. **The client** (`config/kratos_admin.py`, `KratosAdmin`):
   * `GET {KRATOS_ADMIN_URL}/admin/identities/{id}`, the ID URL-encoded, with a 5 s timeout, and never through a proxy (the API is internal, and its answers hold personal details);
   * a URL that isn't `http` or `https` is refused when the client is created. Ruff's S310 still flags `urllib.request.Request` after that check, so its `noqa` says where the scheme is checked;
   * a 404 means no such identity. Anything else (refused, timed out, another HTTP status, a broken or non-JSON answer, no traits) is "Kratos unavailable";
   * Kratos answers 404 for malformed IDs too (checked), so an odd user ID can't stop the lookups.
4. **`list-requests`:** USER ID, EMAIL, FIRST NAME, LAST NAME, VISA ID, VISA NAME, STATUS, STATUS SINCE. Users are looked up once each (sorted), and only when there are requests to show. Warnings follow the table:
   * users with no identity: one line with their count; their EMAIL is `unknown`;
   * Kratos unavailable (or `KRATOS_ADMIN_URL` invalid): one line naming the URL and the reason, no further calls, every user not yet looked up shown as `unknown`;
   * a missing first or last name (only `email` is required) is left blank.
5. **The chart:**
   * the admin CLI Deployment sets `KRATOS_ADMIN_URL=http://kratos:4434`;
   * Kratos's NetworkPolicy has a second rule: the admin CLI pod (`app.kubernetes.io/name: refcloud-admin-cli`) on 4434, nothing else. The policy file's table and the helm README's Network Policies paragraph say so.
6. **The docs:** the admin CLI's `README.md` (the `list-requests` row, the identity paragraph, `KRATOS_ADMIN_URL` in Configuration) and `CLAUDE.md` (the identity rule replaces "users are shown by user ID only", with the testing rule); the docs site's access page; both deploy READMEs' approval steps ("find your user ID by your email"); spec 0010 (what ships, and the end-to-end and deployment checks).
7. **Checked** against a throwaway Kratos (`oryd/kratos:v26.2.0`, in-memory database, the local Kratos config, admin API on `127.0.0.1:54434`) and the throwaway Postgres, with made-up identities only:
   * a full identity, one with only an email, and a user ID with no identity (`unknown`, one warning);
   * Kratos refused (closed port), silently dropped (an unroutable address: one 5 s timeout, then no more calls), and the wrong service (Postgres's port: "Remote end closed connection");
   * a `file:` URL, refused with a warning;
   * no requests: Kratos isn't called (0.4 s against an unreachable address);
   * a normal list takes about half a second.

   Ruff, Pyright, the helm chart's static analysis (lint, kubeconform, Trivy, for the default and AWS values) and the docs site's Prettier pass. The minikube check of the policy is Task 3.

### Task 3: Checks

* **Static analysis:** the admin CLI's (Ruff format and lint, Pyright, the dependency audit), the helm chart's, and `deploy/local`'s.
* **My checks** use made-up identities on a throwaway Kratos and a throwaway Postgres in the session's scratchpad, never the local refcloud's Kratos or database, or real accounts:
  * `list-requests` with known users, a missing identity, a user without a name, and Kratos down;
  * `curated list` through every state, `init` and `onboard` on a small stand-in, and the old names gone.
* **The network policy** rendered and checked in minikube: the admin CLI pod reaches `kratos:4434`; another pod doesn't.
* **The user's checks:** setup with `--reset` in native mode (using the new names), then `curated list`, and `list-requests` with a real request, in native and helm modes.

**Decisions (Task 3):**

Agreed 2026-11-30 (the user):
1. **No staging pass.** The chart gets whatever the feature needs (Task 2), checked locally; production gets it in the year-end update, which spec 0010 rehearses in minikube first.

Checked 2026-11-30:

2. **The static analysis and my checks** are in Tasks 1 and 2 (decisions 8 and 7).
3. **The network policy, in minikube,** in a throwaway namespace, not a refcloud release (none was installed, and a release's Kratos would use the local databases, which hold real accounts):
   * stand-ins: Kratos (`oryd/kratos:v26.2.0`, in memory, no identities) behind a `kratos` Service, and three pods running this branch's admin CLI image (built into minikube), labelled as the admin CLI, as core-api, and as neither;
   * each pod probed the admin API through the admin CLI's own client (`KratosAdmin`, `KRATOS_ADMIN_URL=http://kratos:4434` as the chart renders it; a made-up ID, so a 404 means reached) and the public API;
   * without a policy, every pod reached both ports. With the chart's rendered `kratos` policy:

     | Pod | admin `:4434` | public `:4433` |
     |-|-|-|
     | admin CLI | reached | timed out |
     | core-api | timed out | reached |
     | neither | timed out | timed out |
   * Kratos's readiness probe (on the admin port) kept passing under the policy.

   The namespace and the image were removed afterwards.
4. **Found: minikube's Calico had stopped giving new pods a network** ("connection is unauthorized: Unauthorized": its token expired without being renewed, as in spec 0011). Restarting it (`kubectl --context minikube -n kube-system rollout restart ds calico-node`) fixed it. `refcloud-run-helm.sh` waited for Calico to be ready but didn't catch this, so a helm deploy hung at ContainerCreating.
5. **Fixed on this branch** (asked 2026-11-30, the user): `require_minikube_calico` (`scripts/lib/common.sh`, used by setup and the helm run script) now checks Calico's token once Calico is ready:
   * `calico_cni_token_status` reads the token from Calico's kubeconfig on the node (`minikube ssh`, `/etc/cni/net.d/calico-kubeconfig`) and asks the API server about it with a TokenReview: accepted (`"authenticated":true`), refused (the review answers without it), or can't tell (no token, or no answer). The token is never printed;
   * refused: restart `calico-node` (which writes a new token), wait, and check again; still refused stops the script with what to look at;
   * can't tell: a warning pointing to the helm README's Troubleshooting, and the script carries on;
   * checked in minikube: the real token (accepted, no restart), and with stubs, refused then accepted (a real restart, 17 s), can't tell, and still refused (a real restart, then the error). The helm README's Troubleshooting entry and `deploy/helm/CLAUDE.md` describe it; the manual restart stays documented for a token that expires while the release runs.
6. **The user's checks: passed 2026-11-30**, all as expected:
   * native mode: setup and run; the `dataset` and `dataset curated` help; `curated list` (both onboarded); a second onboard refused; an unknown `-d` refused; the old `dataset init` gone; the Refget set reset, `initialized`, onboarded again; `visa list-requests` with emails and names, and with Kratos unreachable (every user `unknown`, one warning);
   * helm mode: the run script's Calico check and a clean deploy; `curated list` and `visa list-requests` (emails and names) in the admin CLI pod; Kratos's admin API timing out from another pod.
7. **Found when the PR was opened (2026-11-30): the docs site's dependency audit failed** on a new high advisory, [GHSA-g84c-rxfj-3j2c](https://github.com/advisories/GHSA-g84c-rxfj-3j2c) (path traversal in `webpack-dev-middleware` below 7.4.6, which only the development server uses). It isn't caused by this branch. `webpack-dev-server` 5.2.7 (through `@docusaurus/core`) accepts `^7.4.2`, so `npm update webpack-dev-middleware` moved the lockfile from 7.4.5 to 7.4.6 (published 2026-09-03), with no override and no allowlist entry. The audit, Prettier, ESLint, types and the build pass. No other app's lockfile has the package.

## Future Directions

* **Admin-created datasets** (Issue 68): commands for admins to create and change their own datasets (`dataset create`, `dataset list`, and the like), beside the curated group.
* **Tests for the admin CLI:** it has none yet ("TBD" in its `CLAUDE.md`); the refcloud-wide testing framework (spec 0016) covers them.
* **More of Kratos's self-service flows** (asked 2026-11-30): two-factor authentication, email verification, password recovery and account settings. Estimated at about a week of code and testing, plus outside lead time for email. Suggested as its own spec after the year-end production rollout, not before it: a login or 2FA problem over the break, with nobody watching, is the worst failure to ship.
  * **Already in place:**
    * the researcher UI (scaffolded from Ory's Next.js example) has `/settings`, `/recovery` and `/verification` pages. Its `Flow` and `Node` components render every Kratos node type (inputs, the TOTP QR image, recovery-code text, the WebAuthn script);
    * the login page handles `aal` and `refresh`, and `utils/ory/errors.tsx` handles `session_aal2_required` and `session_refresh_required`;
    * Kratos (local and chart) has recovery and verification on, a settings flow with a 15-minute privileged session, and an identity schema that marks the email for verification and recovery;
    * the sidebar's "Manage Profile" entry is there, disabled.
  * **Missing:**
    * **email delivery,** the long pole. Kratos's courier points at `mailslurper`, which exists in neither compose nor the chart, so no email is sent. Locally: a mail catcher (e.g. Mailpit) in compose and the chart (local only). Production: an SMTP provider, probably Amazon SES, through the infra repo. That means a domain identity with DKIM records in `ga4gh.org`'s DNS, a request to leave SES's sandbox (AWS reviews it), SMTP credentials in a Secret, and a sender address with SPF and DMARC. Start the DNS and SES requests early;
    * **password recovery:** a "Forgot password?" link on the login page, and the path from the emailed code to setting a new password;
    * **email verification:** a policy choice. It could be informational, required to log in (Kratos's `require_verified_address`; existing production accounts are unverified and would be locked out until they verify), or required before requesting access (a core-api check);
    * **settings:** enable "Manage Profile", and style and test the profile and password cards, including the re-login before a password change. Changing the email triggers verification again;
    * **2FA, the main design work:**
      * turn on TOTP and lookup secrets (recovery codes), and maybe WebAuthn or passkeys (relying-party settings per environment, more testing);
      * `required_aal: highest_available` for sessions and settings. Then every session check must handle the second factor, including the UI's Hydra login route (`app/api/oauth/login/route.ts`, which today accepts any `whoami` session) and core-api's `OrySessionFilter`;
      * a path for a lost authenticator: recovery codes, plus an admin CLI command that removes a user's 2FA credentials through Kratos's admin API (building on `KratosAdmin`, which is read-only today);
      * optionally, `acr` and `amr` in Hydra's login accept, so passports can say a second factor was used;
    * **testing:** a real Kratos with a mail catcher, TOTP codes generated in the tests, both local modes, then staging.
  * **To check before the December update:** with verification on and nowhere to send mail, Kratos probably tries to send a verification email on every registration and fails. Kratos's courier logs after a test registration would confirm it.