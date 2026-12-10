# Contributing to the GA4GH Reference Cloud

Thank you for your interest in contributing to the GA4GH Reference Cloud. This guide covers how changes are proposed, built, tested, and reviewed. By contributing, you agree that your contributions are licensed under the project's [Apache License 2.0](../LICENSE).

## Code of Conduct

This project follows the [GA4GH Code of Conduct](https://www.ga4gh.org/code-of-conduct/). By participating in this project (creating issues, contributing code, reviewing pull requests, etc.), you agree to uphold it.

## Reporting Security Issues

**Do not open a public issue** for a security vulnerability. If you discover a vulnerability, please report it privately to the maintainers: Jeremy Adams <jeremy.adams@ga4gh.org> and Dashrath Chauhan <dashrath.chauhan@ga4gh.org>. Include what's affected (app, version or commit), how to reproduce it, and its impact. Until a fix ships, keep the details out of public issues, pull requests, commits, and docs.

## Ways to Contribute

* **Report a bug:** open a [GitHub issue](https://github.com/ga4gh/ga4gh-reference-cloud/issues) describing the bug you encountered and how to reproduce it.
* **Request a feature:** open a [GitHub issue](https://github.com/ga4gh/ga4gh-reference-cloud/issues) describing the feature you would like to see implemented.
* **Improve the docs:** the READMEs, the public docs site (`apps/docs`), and the planning docs in `docs/`.
* **Contribute code:** pick up an issue (comment on it first, so work isn't duplicated), or open one for what you'd like to change.

## Getting Set Up

1. Fork the repository to your personal GitHub space. If you have already forked it, ensure your `develop` branch is in sync with the `develop` branch of the original `ga4gh` fork.
2. Create a new branch off of `develop`. Use the following template to name the branch:
    * `{initials}-iss-{issue_number}-{description}` e.g. `ja-iss-99-fix-docs`
3. Follow the instructions in the root [README](../README.md) to install dependencies and initialize the refcloud on your local machine.
4. Modify the codebase to fulfill what is described in the issue (i.e. fix the bug, implement the feature, or modify the docs). Be sure to review the repo layout before starting to ensure your modifications are implemented in the right place.

## How Changes Are Made

### Branches

* `develop` is where work is integrated; `main` holds releases. **Open pull requests against `develop`**, never `main`.
* Name your branch after its issue: `<your initials>-iss-<issue number>-<short description>`, e.g. `ja-iss-47-testing-framework`.

### Commits

* Keep commits focused, with a short, lowercase summary of what changed, e.g. `fix security audit in docs app`
* Commit lockfiles with the dependency changes that produced them.

### Pull Requests

* When your branch is ready for review, open a [New Pull Request](https://github.com/ga4gh/ga4gh-reference-cloud/compare) at the original GA4GH fork with the following settings:
    * Click "compare across forks"
    * base repository: `ga4gh/ga4gh-reference-cloud`
    * base: `develop`
    * head repository: (your fork)
    * compare: (your feature branch)
* Add a short, descriptive title for your PR
* In the description box, reference the original issue number and provide a short yet comprehensive description of your contributions.
* CI runs static analysis checks as well as tests. All of them must pass before the branch can be merged.
* A maintainer will review and perform the final merge. Address review comments with new commits rather than force-pushing, so the conversation stays readable.

## Before You Open a Pull Request

Before you open a pull request, please ensure:

* [ ] **Tests pass:** `./scripts/refcloud-test.sh <app>...` runs the unit and integration tests as CI does (integration tests need Docker; `--unit` skips them). See the [testing guide](./TESTING.md).
* [ ] **New behaviour has tests,** or a fixed bug has had its tests updated.
* [ ] **Static analysis passes** for each app you changed (formatting, linting, type checks, security rules, dependency audit: commands in its README). For `deploy/local`, the helm chart or the GitHub workflows, run
`./scripts/refcloud-static-analysis-{deploy-local,helm,workflows}.sh`.
* [ ] **No secrets are staged:** `./scripts/refcloud-static-analysis-secrets.sh staged`.
* [ ] **Docs are up to date:** the READMEs, `CLAUDE.md` files and docs site pages are updated if necessary.
* [ ] **For a change to the deployed refcloud:** it works in local helm mode, and the journey tests pass (`helm --kube-context minikube test refcloud --logs`).

## Coding Conventions

Each app's tools are pinned, so local runs match CI. Fix formatting with the app's formatter before committing:

| App | Formatting | Linting and type checks |
|-|-|-|
| `apps/core-api` (Java, Spring Boot) | Spotless (palantir-java-format): `./gradlew spotlessApply` | javac warnings as errors, Checkstyle, SpotBugs: `./gradlew staticAnalysis` |
| `apps/admin-cli` (Python) | Ruff: `uv run ruff format` | Ruff (including Bandit's security rules), Pyright |
| `apps/researcher-ui`, `apps/docs`, `tests/journeys` (TypeScript) | Prettier: `npm run format` | ESLint, `tsc`, Semgrep |

Each app's `CLAUDE.md` lists its own conventions. A few apply everywhere:

* **Database schema changes go through Liquibase only** (`apps/core-api/liquibase/dbchangelog.xml`), with a rollback for each changeset. Never let Hibernate create or change tables. Timestamps are `timestamptz`, in UTC.
* **Silencing a linter needs a reason:** a `# noqa`, `@SuppressFBWarnings` or `eslint-disable` without a comment explaining why won't pass review.
* **Configuration has one source:** e.g. compute connections live only in the connections file, which core-api and the admin CLI both read.

## Dependencies and Supply Chain

* **Every resolved version is locked and committed:** `gradle.lockfile` (strict; refresh with `./gradlew dependencies --write-locks`), `uv.lock` and `package-lock.json`. Never edit a lockfile by hand.
* **Prefer releases that have been out for at least two weeks.** Brand-new releases are where compromised packages tend to appear.
* **Dependency audits must pass** (high and critical). Fix a finding by upgrading. Allowlist one only when no usable fix exists, with a comment giving the reason and when to remove it.
* **Pin GitHub Actions to a full commit SHA** (version as a trailing comment) and Docker images by version, plus digest where the repo already does. See `.github/workflows/README.md`.
* Prefer what a framework already provides (e.g. Spring Boot's managed dependencies) over adding a new library.

## Secrets and Personal Data

* **The repo is public, and anything pushed can't be fully removed.** Never commit credentials, tokens, real email addresses or account details. GitHub push protection and gitleaks scan every push. The dev-only defaults used locally are allowlisted in `.gitleaks.toml`, each with a reason.
* **Use made-up identities in tests and examples** (`example.org` addresses). Never use real accounts or real people's data in tests, logs, screenshots or issues.

## AI-Assisted Contributions

AI tools may be used to help write code and docs, as described in the README's AI disclosure. You are responsible for everything you submit: review it, verify that it's correct, and make sure you understand it. The `CLAUDE.md` files describe the codebase for AI coding assistants as well as for people; keep them up to date when you change what they describe.

## Releases

The refcloud uses lockstep versioning: every app's image carries the same tag, derived from `git describe --tags`. Maintainers cut releases by tagging `main` (e.g. `v0.2.0`). CI builds and pushes the images, and deployments follow the steps in `deploy/helm/README.md`.

## Questions

For general inquiries and to stay up-to-date with reference cloud development, please join the `#reference-cloud` channel in the GA4GH Slack Workspace.
