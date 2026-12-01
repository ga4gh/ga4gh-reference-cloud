# Project Guide: GA4GH Reference Cloud Core API

## Project Overview & Architecture

This repo serves as the refcloud's core backend layer.

* **Tech Stack:** Java Spring Boot, PostgreSQL, Liquibase

### Directory Layout
* `src/main` - Main Java/Spring Boot application code
* `src/test/` - Unit tests
* `src/integrationTest/` - Integration tests (Testcontainers; `./gradlew integrationTest`)
* `liquibase/` - Contains config and commands to apply database migrations via liquibase

---

## Core Commands

### Development & Build

* Start local dev server: `./gradlew bootRun`

### Code Quality & Validation

All tools are pinned in `build.gradle`, so local runs match CI (`.github/workflows/static-analysis-core-api.yml`).

* Run all static analysis: `./gradlew staticAnalysis`
* Compile (javac `-Xlint:all -Werror`, `processing` excluded for Lombok): `./gradlew compileJava compileTestJava compileIntegrationTestJava`
* Check formatting (Spotless + palantir-java-format, 4-space indent, 120 columns): `./gradlew spotlessCheck`
* Run linter (Checkstyle, non-formatting rules only): `./gradlew checkstyleMain`
* Find bugs and security issues (SpotBugs + Find Security Bugs, medium confidence and above): `./gradlew spotbugsMain`
* Audit `gradle.lockfile` (every configuration, runtime through build tooling) for HIGH/CRITICAL CVEs (Trivy, pinned Docker image; needs only Docker; not part of `staticAnalysis`): `./scripts/audit-deps.sh`. Fix findings by upgrading (Spring-managed libraries: bump the Spring Boot plugin) and refreshing the lock; only add an ID to `.trivyignore` when no usable fix exists, with a reason comment.
* Dependency locking is strict: after any dependency change, run `./gradlew dependencies --write-locks` and commit `gradle.lockfile`, or the build fails. Never hand-edit the lockfile.
* Fix formatting: `./gradlew spotlessApply` (run it before committing; Checkstyle has no auto-fix)
* Formatting belongs to Spotless only; `config/checkstyle/checkstyle.xml` must not add layout rules, or the two tools will disagree.
* Suppress a SpotBugs finding in code with `@SuppressFBWarnings(value = "...", justification = "...")` (always with a justification); project-wide exclusions go in `config/spotbugs/exclude.xml`, each with a reason. Suppress Checkstyle with `@SuppressWarnings("checkstyle:<rule>")` and a comment.
* The Dockerfile runs `gradle bootJar` (with `gradle.lockfile` copied in, so the image uses the locked versions), so the image build doesn't run static analysis or tests; CI is the gate. The dependency audit also runs weekly, so a new advisory can fail CI without code changes.
* The image is built from the repo root (`docker build -f apps/core-api/Dockerfile .`), so it can bundle `compute/workflows/` (at `/app/compute/workflows`, with `ga4gh.refcloud.compute.wes.bundled-workflows-base-dir` set to `/app`). It also installs `git`, which WES uses to fetch allowlisted workflows. The root `/.dockerignore` is an allowlist of what the build sees: a new file or directory the Dockerfile copies (e.g. a new Gradle config file) must be added there, or the build won't find it.

### Testing

Tests run in CI on every pull request that changes core-api (`.github/workflows/test-core-api.yml`, required check `Test (core-api)`), and for changes to `deploy/local/compute/connections.yml`, which `ComputeConfigTest` reads. `./scripts/refcloud-test.sh core-api` runs the same (unit and integration tests) from the repo root.

* Run the unit tests (TestNG), then the coverage report: `./gradlew test`. Reports: `build/reports/tests/test/index.html`, and coverage in `build/reports/jacoco/test/html/index.html` (JaCoCo; reported, no threshold).
* Run specific tests: `./gradlew test --tests '*ComputeConfigTest'`, or one method: `--tests '*ComputeConfigTest.absoluteStorageRootIsKept'`. Gradle skips tests that are up to date: add `--rerun` to run them again.
* Tests live in `src/test/java`, fixtures in `src/test/resources` (`.gitignore` must not hide them: spec 0012 found `*.log` fixtures missing from fresh checkouts).
* Locally the console shows every test and its output; in CI (`CI` set) only failures, with full stack traces, and skips. The HTML report keeps each test's output either way.
* **Integration tests** (spec 0016, Task 7): `./gradlew integrationTest` (needs Docker; `./gradlew test` stays Docker-free). Reports in `build/reports/tests/integrationTest/` and `build/reports/jacoco/integrationTest/`. CI runs them after the unit tests, in the same workflow. They live in `src/integrationTest/java` (their own source set and dependencies in `build.gradle`; Checkstyle and SpotBugs skip them, like the unit tests):
  * `testsupport/TestDatabase`: one Postgres per test JVM (Testcontainers), with the `data_connect_reader` role created first and the changelog applied by the Liquibase image with the migration image's command. Images are pinned by digest; keep the Liquibase version in sync with `liquibase/Dockerfile`.
  * `RepositoryIntegrationTest` (a `@DataJpaTest` slice, `ddl-auto=validate`, each test's transaction rolled back) for repository queries; `ApplicationIntegrationTest` (`@SpringBootTest` + MockMvc) for anything request-shaped. WES's checks live in `WesRunService` and read the database, so the request tests use the whole application rather than `@WebMvcTest` slices (decided in Task 7).
  * In the application tests, passports are signed by `TestJwks` (a JWKS on 127.0.0.1 that `jwk-set-uri` points at), so the real decoder and every security chain run. The compute connection is the test one (`TestConnections`, under `build/integrationTest/compute/`, set by `build.gradle` before the JVM starts); its health check, run preparation and the host process runner are mocks, so no engine, download or workflow copy ever runs, and the schedulers wait an hour. Every subclass shares one cached context: don't add mocks or properties in a subclass. Each class resets the rows (`TestRows.reset()`) in `@BeforeClass` and writes its own with SQL, as the admin CLI would.
  * TestNG gotchas: don't use `dependsOnMethods` across a class's tests (TestNG runs dependent tests after every other class's, whose resets remove the rows); and MockMvc's `param()` adds a value rather than replacing one (Spring joins repeated values with commas), so build a request's fields from a map.

---

## 🎨 Code Style & Preferences

### Architecture & Framework Patterns
* **Dependency Injection:** Use constructor injection as much as possible. Never use `@Autowired` on fields unless absolutely necessary. Mark dependencies as `final`.
* **Data Flow Architecture:** Strict tier separation: `Controller/Resource` -> `Service` -> `Repository`. Controllers must never access repositories directly.
* **DTO Mapping:** Use explicit mappers (e.g., MapStruct or manual static factory methods). Do not leak `@Entity` objects to the Controller/API layer.
* **Asynchronous Execution:** Use `@Async` only on void or `CompletableFuture` returning service methods; always specify a custom named executor pooling bean.

### Java & Spring Idioms
* **Modern Java:** Prefer Java 17/21 features: use `record` classes for DTOs/Value Objects, block strings for multiline SQL, and switch pattern matching.
* **Null Safety:** Avoid returning `null`. Return `Optional<T>` for service lookups that may fail to find a record.
* **Lombok Usage:** Use `@RequiredArgsConstructor` for dependency injection. Avoid `@Data` on `@Entity` classes to prevent infinite recursion in `toString()`/`hashCode()` via JPA relationships; use `@Getter` and `@Setter` explicitly instead.
* **Exception Handling:** Use a centralized `@ControllerAdvice` / `@RestControllerAdvice` handler with `@ExceptionHandler` methods. Do not catch-and-swallow exceptions in services.

---

## ⚠️ Behavioral Guardrails & Rules

* **Database Migration Guard:** Never let Hibernate auto-generate or modify production schemas (`ddl-auto: update`). Always request or generate explicit Liquibase or Flyway migration scripts when entity structures change. Entity field types must match their columns (e.g. `Long` ↔ `BIGINT`, `Instant` ↔ `TIMESTAMP WITH TIME ZONE`). Check with a one-off run against a fully migrated database: `SPRING_JPA_HIBERNATE_DDL_AUTO=validate ./gradlew bootRun`. Startup fails on the first mismatch, so fix it and re-run until it starts. The whole schema validates as of compute Task 3.
* **Data Connect data models are `json`, not `jsonb`:** `data_connect_table_type.data_model_template` and `data_connect_search.data_model` use `json` so the data model's `properties` (the table's columns) keep their authored order; `jsonb` reorders object keys. Keep any new data model column `json`. Databases seeded while `data_model_template` was `jsonb` need `./scripts/refcloud-setup.sh --reset` to restore the authored order.
* **Compute engines:** each platform type has a `WorkflowEngine`. `NextflowEngine` (nextflow-funnel-docker) runs Nextflow as a host process; `NextflowKubernetesEngine` (nextflow-funnel-kubernetes) runs a Kubernetes Job per run through `KubernetesClient` (plain `java.net.http` and Jackson, as core-api's in-cluster service account; no Kubernetes client library). On a shared filesystem both use the launcher script (`resources/compute/run-launcher.sh`); on S3 storage the Job runs the Nextflow image's `refcloud-run-s3` instead (`compute/images/nextflow/`), which fetches the run's files from its prefix and uploads the logs and exit code. Either way the exit-code file (`engine.exitcode`, read through `RunStorage`) is how a run ended: a Job's own status can't tell (the launcher exits 0 either way). The run-scoped TES token, and on S3 the run's storage credentials, reach a Job only through a per-run Secret, never in the Job's spec. The Job has no DNS: its TES endpoint uses core-api's own address, and a storage endpoint keeps its name (TLS needs it, e.g. AWS's interface endpoint), pinned in the Job's `/etc/hosts` (`hostAliases`) to the address core-api resolves it to at launch. A connection's engine can place the Job (`node-selector`, a list of key and value pairs, since Spring drops slashes from map keys; `tolerations`) and give it an SELinux level (`selinux-level`, shared with Funnel's pods so they can share volumes on nodes that enforce SELinux); every Job carries `karpenter.sh/do-not-disrupt`.
* **Compute run storage:** a run's files live in its connection's storage (`compute/storage/RunStorage`): a directory on a shared filesystem (`SharedFilesystemRunStorage`), or a prefix in an S3 bucket (`S3RunStorage`, spec 0012). `compute_run.run_directory` and `workflow_path` hold a path or an `s3://` location. WES preparation, output and log reads, TES's file-location rule, clean-up and the storage health check all go through `RunStorages`, so new code that touches run files should too, never `Path.of(run.getRunDirectory())` outside an engine that only runs on a shared filesystem. On S3, each run's engine gets its own STS credentials limited to its prefix (`RunStorage.issueRunCredentials`), issued at launch for `ComputeRunConfig.engineLifetime` and passed only through the run's Secret; startup refuses an S3 connection whose runs could outlive them. **Orphaned run files:** `OrphanedRunFilesSweeper` (every `orphan-sweep-interval`, default 1 h) deletes `runs/<run id>/` directories or prefixes that no `compute_run` row names and that haven't changed for `orphan-grace-period` (default 1 h; WES allocates a run's directory just before inserting its row). Rows go when the admin CLI deletes a user or a platform. So a core-api must only ever run against the database its run storage belongs to: started against another database (e.g. a throwaway one, with the local connections file), it would delete the local runs' files after the first interval. Tests that boot core-api use a temporary connections file. STS requests go to the connection's `sts-endpoint` when it names one (RustFS issues them at its own address), and otherwise to AWS's regional STS: never to the storage `endpoint`, which on AWS is an S3 interface endpoint that answers STS requests with errors (spec 0013, Task 8).
* **The AWS SDK's HTTP client is `url-connection-client`:** `build.gradle` excludes the SDK's default Apache and Netty clients (core-api makes only synchronous calls, and Spring Boot pins `httpcore5` at a version with HIGH CVEs). Don't add them back. The SDK's versions come from its BOM.
* **Compute connections come only from the connections file:** `ComputeConfig` (`ga4gh.refcloud.compute`) binds from the file imported via `spring.config.import` (`REFCLOUD_COMPUTE_CONNECTIONS_FILE`, default `deploy/local/compute/connections.yml`), which the admin CLI also reads. Don't add connection settings to `application.yml` or override them with env vars, or the two apps disagree. Resolve relative paths with `ComputeConnections`, never against the working directory.
* **Postgres `CHECK` constraints pass on `NULL`:** a regex or comparison on a nullable column evaluates to `NULL` (which passes) when the column is null. Use explicit `IS NOT NULL` / `num_nulls(...) = 0`, or wrap in `COALESCE(..., FALSE)`.
* **Timestamps are `timestamptz` and UTC:** every timestamp column is `TIMESTAMP WITH TIME ZONE`, mapped to `java.time.Instant`, and serialized as RFC 3339 UTC (e.g. `2026-11-11T20:24:16Z`). New timestamp columns follow the same rule; never use `TIMESTAMP WITHOUT TIME ZONE` or `LocalDateTime` for stored or API times.
* **Never register an `AuthenticationProvider` as a Spring bean:** Spring Security adds a lone `AuthenticationProvider` bean to the *global* `AuthenticationManager`, which every filter chain falls back to when its own provider fails, so its tokens would authenticate on every path. Construct providers inside the one `SecurityFilterChain` that needs them (as `SecurityConfig` does for run-scoped TES tokens, `rcrun_…`), wrapped in a `ProviderManager` with no parent.
* **Validate Bean Validation Constraints:** When writing or modifying API inputs, always ensure validation annotations (e.g., `@Valid`, `@NotBlank`, `@Size`) are placed on Controller endpoints and target DTO records.
* **Idempotency & Transaction Control:** Always explicitly declare `@Transactional(readOnly = true)` at the class level for read services, and override with a mutable `@Transactional` only on write methods.
* **Test Isolation:** When generating tests, use `@WebMvcTest` for slice-testing controllers and `@DataJpaTest` for repositories. Avoid defaulting to a heavy, slow `@SpringBootTest` unless a full integration test is explicitly requested. (The integration tests' request checks are such a case: `ApplicationIntegrationTest`, one shared context; spec 0016, Task 7.)
* **Review Generated Dependencies:** Before adding new third-party libraries to `pom.xml` or `build.gradle`, stop and check if Spring Boot Starter dependencies already provide a managed, version-compatible solution.
