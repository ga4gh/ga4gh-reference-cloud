# Project Guide: GA4GH Reference Cloud Admin CLI

## Project Overview & Architecture

This repo serves as a commandline interface (CLI) utility to help with initial preparation of the refcloud database as well as data onboarding.

* **Tech Stack:** Python, UV, PostgreSQL, sqlalchemy

### How It Works

* The database schema is owned and migrated by the `refcloud-api` backend repo. This CLI does not create tables; `DatabaseEngine` reflects the existing schema at startup, so backend migrations must have been applied first.
* Database connection is configured via `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and the Ory admin APIs via `KRATOS_ADMIN_URL` and `HYDRA_ADMIN_URL` (see `config/env_config.py` for local defaults).
* The datasets GA4GH curates are defined in `CURATED_DATASETS` (`config/constants.py`) and managed by the `dataset curated` commands (`handlers/dataset/curated/`); `dataset reset` and `dataset delete` work on any dataset. Adding a curated dataset means adding an entry there plus a custom onboarding function in `custom_onboarding/` that yields `drs_object_set` dicts (see existing onboarders for the shape). Dataset ids must be lowercase snake case (`^[a-z_][a-z0-9_]*$`), visa ids must be `ga4gh_visa:{dataset_id}`, and each dataset needs at least one Data Connect table; `validate_curated_datasets()` enforces this. Each dataset's Data Connect tables are listed in its `data_connect_tables` entry; table names are derived as `refcloud.{dataset_id}.{table_type}`.
* A curated dataset's status (`curated_dataset_status()`, shown by `dataset curated list`) is read from the database: not initialized (no `dataset` row), initialized (no DRS objects or Data Connect tables), onboarding incomplete (objects without all its tables: running or failed), onboarded (all its tables). It relies on onboarding registering the Data Connect tables only after every object is loaded; keep that order.
* Onboarding reads from public S3 buckets using unsigned requests.
* Timestamps are UTC: database sessions run with `timezone=UTC` (`DatabaseEngine`), and values written must be timezone-aware (`datetime.now(datetime.UTC)`, or S3's `LastModified` as returned). Never write zone-less strings via `strftime`.
* Compute platforms (`compute_platform`, their visa, `compute_platform_workflow` allowlist) are written only by the `compute-platform` commands (`handlers/compute_platform/`). They validate against the connections file (`config/compute_connections.py`, `REFCLOUD_COMPUTE_CONNECTIONS_FILE`, default `../../deploy/local/compute/connections.yml`, the same file core-api imports): unknown connection keys and per-user limits above a connection's ceilings are refused. The CLI reads only kebab-case keys from that file. A platform and its visa are created and deleted together (one transaction; delete cascades to access requests and the allowlist), and a platform starts disabled.
* Allowlist sources (`handlers/compute_platform/sources.py`): git and TRS entries are resolved to a full commit sha when added, with `git ls-remote` (git is installed in the Docker image). Branches and short shas are refused. Only GitHub-hosted repositories are supported. `workflow_url`: git `https://github.com/{owner}/{repo}/blob/{sha}/{main_script}`, TRS the canonical descriptor URL, bundled `refcloud:bundled/{name}`. A bundled name must exist under `compute/workflows/nextflow/`, checked against `REFCLOUD_BUNDLED_WORKFLOWS_BASE_DIR` (default `../..`, the repo root from `apps/admin-cli`; `/app` in the image).
* The Docker image is built from the repo root (`docker build -f apps/admin-cli/Dockerfile .`), so it can bundle `compute/workflows/`. The root `/.dockerignore` is an allowlist of what the build sees: a new file or directory the Dockerfile copies must be added there.
* Access requests are `passport_user_visa_assertion` rows (status enum `passport_visa_assertion_status`). core-api creates them as `Requested`; the `visa` commands are the only supported way to change their status (no raw SQL). `NotRequested` and `Expired` exist in the enum but are never set by the CLI.
* `visa list-requests` also shows each requester's email, first name and last name, read from Kratos's admin API (`config/kratos_admin.py`; `KRATOS_ADMIN_URL`, default `http://127.0.0.1:4434`, `http://kratos:4434` in the chart, where Kratos's network policy admits only the admin CLI pod on 4434). The user ID is the Kratos identity ID. One GET per distinct user, with a 5 s timeout and no proxy: a 404 shows the user as unknown, and any other failure stops the lookups with one warning, so the list always works. Personal details go only to the admin's terminal: never log them or write them to files, and test with made-up identities on a throwaway Kratos, never real accounts. Every other command identifies users by user ID only (decided in spec 0015).
* `user delete` (`handlers/user/delete.py`, spec 0016) deletes a researcher: found by email through Kratos (`find_identity_by_email`, `credentials_identifier`, which ignores case) or by user ID; refused while they have a run that isn't finished (`list_unfinished_runs`). Then, in order: their rows in one transaction (`delete_user_rows`: access requests, runs, tasks, saved searches, `passport_user`), their Hydra sessions (`config/hydra_admin.py`, `HYDRA_ADMIN_URL`; Hydra's subject is the Kratos identity ID), and the Kratos identity, last so a rerun by email still finds them. It stops at the first failure; a rerun is always safe. No such user exits 1 unless `--if-exists`. core-api's sweep deletes the runs' files once the rows are gone. The Kratos and Hydra clients share `config/ory_admin.py`: `http`/`https` only, never through a proxy, a 5 s timeout, one exception for every failure.
* `resources/seed/data-connect/` holds Data Connect seed content (table types, data models, internal queries). Its README defines the contract with `refcloud-api`; keep the two in sync.

### Directory Layout

* `src/refcloud` - all source code and resources
* `src/refcloud/resources` - non-python resource files (e.g. JSON files, SQL templates)

---

## Core Commands

### Development, Build, & Run

* Build project: `uv sync`
* Run CLI: `uv run refcloud`
* Seed platform-wide data (required before any `dataset curated init` / `dataset curated onboard`): `uv run refcloud seed`
* List the curated datasets and their status (works before `seed`): `uv run refcloud dataset curated list`
* Initialize an empty curated dataset: `uv run refcloud dataset curated init -d {DATASET_ID}` (`-d` accepts only the curated ids)
* Onboard a curated dataset's reference data (only an initialized dataset): `uv run refcloud dataset curated onboard -d {DATASET_ID}`
* Delete an existing dataset: `uv run refcloud dataset delete -d {DATASET_ID}`
* Reset a dataset (delete all data, preserve dataset and passport visas): `uv run refcloud dataset reset -d {DATASET_ID}`
* List all visas, what each gates (a dataset or a compute platform; the database guarantees exactly one), and request counts by status: `uv run refcloud visa list`
* List access requests, with each requester's email and name from Kratos (default `Requested`; `-s {status|all}`, `-v {VISA_ID}`): `uv run refcloud visa list-requests`
* Create a compute platform (starts disabled): `uv run refcloud compute-platform init -p {ID} --name ... --description ... --connection {KEY} [--max-... N]`
* Manage compute platforms: `uv run refcloud compute-platform {list|update|enable|disable|delete} ...`
* Manage a platform's workflow allowlist: `uv run refcloud compute-platform allowlist {add|list|remove} -p {ID} ...`
* Delete a researcher and their data (asks first; `-y` skips it, `--if-exists` succeeds when there's no such user): `uv run refcloud user delete --email {EMAIL}` or `-u {USER_ID}`
* Approve / deny / revoke an access request: `uv run refcloud visa {approve|deny|revoke} -u {USER_ID} -v {VISA_ID}`. Allowed transitions live in `TRANSITIONS` (`handlers/visa/status.py`): approve from Requested, Denied or Revoked; deny from Requested; revoke from Approved. The update re-checks the status in the same statement, so concurrent admins can't double-apply a transition.

### Code Quality & Validation

Ruff and Pyright are pinned in the `dev` dependency group (`uv.lock`), so local runs match CI (`.github/workflows/static-analysis-admin-cli.yml`). Config lives in `pyproject.toml`.

* Check formatting: `uv run ruff format --check`
* Run linter (includes the Bandit `S` security rules): `uv run ruff check`
* Run type checks (Pyright, standard mode): `uv run pyright`
* Audit `uv.lock` (runtime and dev dependencies) for HIGH/CRITICAL CVEs (Trivy, pinned Docker image; needs only Docker): `./scripts/audit-deps.sh`. Fix findings with `uv lock --upgrade-package <name>`; only add an ID to `.trivyignore` when no usable fix exists, with a reason comment.
* Fix formatting and auto-fixable lint errors: `uv run ruff format && uv run ruff check --fix`
* CI fails if any of these checks fails (the audit also runs weekly, so a new advisory can fail CI without code changes). Don't silence a rule with `# noqa` or `# pyright: ignore` without a comment explaining why; prefer a real fix (e.g. `hashlib.md5(..., usedforsecurity=False)` for checksums).

### Testing

Tests run in CI on every pull request that changes the admin CLI (`.github/workflows/test-admin-cli.yml`, required check `Test (admin-cli)`). `./scripts/refcloud-test.sh admin-cli` runs the same (unit and integration tests) from the repo root. pytest, pytest-cov and testcontainers are pinned in the `dev` group; config in `pyproject.toml`.

* Run the unit tests: `uv run pytest`. With coverage (reported, no threshold): `uv run pytest --cov --cov-report=term --cov-report=html` (report in `htmlcov/`).
* Run specific tests: `uv run pytest tests/test_cli_smoke.py`, one test: `uv run pytest tests/test_cli_smoke.py::test_curated_datasets_are_valid`, or by name: `uv run pytest -k curated`.
* Tests live in `tests/`. Unit tests never touch a real database or Kratos: use stand-ins (and click's `CliRunner` for commands). Ruff allows `assert` there (`S101` is ignored for `tests/**`), and Pyright checks them too.
* Stand-ins (`tests/conftest.py`): the `fake_database` fixture is a `MagicMock` that handlers get from `DatabaseEngine()` once installed in their modules (`fake_database.install("refcloud.handlers.visa.status")`); set its methods' return values per test. Kratos is a fake client patched over `KratosAdmin`, or a local HTTP server for `KratosAdmin` itself (`tests/test_kratos_admin.py`); `git ls-remote` and TRS requests are stubbed (`tests/test_sources.py`). Every identity in a test is made up.
* A test that pins a fixed bug says so in a comment (what used to happen, and the spec).
* **Integration tests** (spec 0016, Task 7): `tests/integration/`, run with `uv run pytest -m integration` (needs Docker); `pyproject.toml`'s `addopts` (`-m "not integration"`) leaves them out of plain `uv run pytest`, and `tests/integration/conftest.py` marks everything there. CI runs them after the unit tests, in the same workflow, which also runs for changes to core-api's changelog and `deploy/local/ory/`.
  * The session's `services` fixture starts Postgres (the `data_connect_reader` role first, then core-api's changelog applied by the Liquibase image with the migration image's command), Kratos and Hydra (`DSN=memory`, the local configs mounted read-only), with images pinned by digest (keep them in sync with core-api's Liquibase `Dockerfile` and `deploy/local/docker-compose.yml`). It points the environment at them (plus a temporary connections file and the repo's bundled workflows), resets the `EnvConfig` and `DatabaseEngine` singletons so they read it, and asserts the CLI's config names the containers before any test runs: the tests delete data.
  * `db` empties the tables first and gives a connection for writing rows (as core-api would) and checking results; `kratos` deletes every identity first and creates made-up ones through the admin API; `refcloud(*args)` runs the CLI in-process with `CliRunner`. Onboarding's S3 listing is stubbed (`monkeypatch` the curated dataset's `custom_onboarding_function`).
  * They cover what the stand-ins can't: the SQL against the real schema (constraints, cascades, enums), and the Kratos and Hydra admin API calls (`visa list-requests`, `user delete`).

---

## ⚠️ Behavioral Guardrails & Rules

* Onboarding is not transactional or idempotent: each insert commits individually, so `dataset curated onboard` refuses a dataset that already has data (onboarded, or partially onboarded by a running or failed run). To recover from a failed run, `dataset reset`, then `dataset curated onboard`. Avoid `dataset delete` for recovery: it cascades to `passport_visa` and destroys researcher access grants.
* Never run `dataset delete`, `dataset reset`, `dataset curated onboard` or `user delete` against a non-local database without explicit confirmation.
* The CLI requires the `refcloud-api` data connect migration (`data_connect_table`) to be applied to the target database.
