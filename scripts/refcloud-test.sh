#!/usr/bin/env bash

# Runs the apps' tests, as the test-<app>.yml workflows do on pull requests (spec 0016).
#
#   ./scripts/refcloud-test.sh               test every app
#   ./scripts/refcloud-test.sh <app>...      test specific apps:
#       core-api        unit tests (TestNG, ./gradlew test), then the integration tests (./gradlew integrationTest),
#                       each with its coverage report (JaCoCo)
#       admin-cli       unit tests (pytest), then the integration tests (pytest -m integration), each with coverage
#       researcher-ui   unit tests (Vitest), with coverage, then the production build (next build)
#       docs            the production build (fails on a broken link)
#   ./scripts/refcloud-test.sh --unit [<app>...]
#                                            skip the integration tests (they need Docker)
#
# The integration tests (spec 0016, Task 7) start their own Postgres, migrated with core-api's changelog by the
# Liquibase image, and for the admin CLI in-memory Kratos and Hydra, all in Docker through Testcontainers. They never
# touch the local refcloud's database, Ory or run storage, so they're safe while it runs.
#
# Uses each app's own toolchain, as native mode does: a JDK for core-api, uv for the admin CLI, Node and npm for the
# researcher UI and the docs (run 'npm ci' in their directories first), and Docker for the integration tests. It
# checks for them but never installs them. Reports: apps/core-api/build/reports/, the admin CLI's htmlcov/ (unit) and
# reports/integration-coverage-html/, and the UI's coverage/.
#
# Written for bash 3.2 (macOS) as well as CI, so it avoids zsh and bash 4 features. Run from the repo root.

set -uo pipefail

APPS="core-api admin-cli researcher-ui docs"

# 1 runs the integration tests too (the default); --unit sets 0
INTEGRATION=1

# ##############################
# FUNCTIONS
# ##############################

log_info() {
  echo "[INFO] $1"
}

log_error() {
  echo "[ERROR] $1" >&2
}

require_command() {
  if ! command -v "$1" > /dev/null 2>&1; then
    log_error "$1 not found: $2"
    return 1
  fi
}

# the integration tests' containers need a running Docker daemon
require_docker() {
  require_command docker "install Docker (see the root README's requirements), or pass --unit" || return 1
  if ! docker info > /dev/null 2>&1; then
    log_error "Docker isn't running: start it for the integration tests, or pass --unit"
    return 1
  fi
}

require_node_modules() {
  if [ ! -d "apps/$1/node_modules" ]; then
    log_error "apps/$1/node_modules not found: run 'npm ci' in apps/$1 first"
    return 1
  fi
}

test_core_api() {
  require_command java "install the JDK (see the root README's requirements)" || return 1
  if [ "${INTEGRATION}" -eq 0 ]; then
    log_info "core-api: unit tests (./gradlew test) and coverage (build/reports/jacoco/test/html)"
    (cd apps/core-api && ./gradlew test)
    return
  fi
  require_docker || return 1
  log_info "core-api: unit and integration tests (./gradlew test integrationTest) and coverage (build/reports/jacoco/)"
  # --continue: the integration tests run even if a unit test fails, as in CI
  (cd apps/core-api && ./gradlew --continue test integrationTest)
}

test_admin_cli() {
  require_command uv "install uv (see the root README's requirements)" || return 1
  log_info "admin-cli: unit tests (pytest) and coverage (htmlcov/)"
  local failed=0
  (cd apps/admin-cli && uv run pytest --cov --cov-report=term --cov-report=html) || failed=1
  if [ "${INTEGRATION}" -eq 1 ]; then
    if require_docker; then
      log_info "admin-cli: integration tests (pytest -m integration) and coverage (reports/integration-coverage-html/)"
      (cd apps/admin-cli && uv run pytest -m integration --cov --cov-report=term \
        --cov-report=html:reports/integration-coverage-html) || failed=1
    else
      failed=1
    fi
  fi
  return ${failed}
}

test_researcher_ui() {
  require_command npm "install Node.js (see the root README's requirements)" || return 1
  require_node_modules researcher-ui || return 1
  log_info "researcher-ui: unit tests (vitest) and coverage (coverage/), then the production build"
  # the build runs even if the tests fail, as in CI, so a single run reports every problem
  local failed=0
  (cd apps/researcher-ui && npm run test:coverage) || failed=1
  (cd apps/researcher-ui && NEXT_TELEMETRY_DISABLED=1 npm run build) || failed=1
  return ${failed}
}

test_docs() {
  require_command npm "install Node.js (see the root README's requirements)" || return 1
  require_node_modules docs || return 1
  log_info "docs: the production build (fails on a broken link)"
  (cd apps/docs && npm run build)
}

run_app() {
  case "$1" in
    core-api) test_core_api ;;
    admin-cli) test_admin_cli ;;
    researcher-ui) test_researcher_ui ;;
    docs) test_docs ;;
    *)
      log_error "unknown app: $1 (expected one of: ${APPS})"
      return 2
      ;;
  esac
}

# ##############################
# MAIN
# ##############################

if [ ! -d apps ] || [ ! -d scripts ]; then
  log_error "run this script from the repo root"
  exit 2
fi

if [ "${1:-}" = "--unit" ]; then
  INTEGRATION=0
  shift
fi

if [ $# -eq 0 ]; then
  # shellcheck disable=SC2086 # word-split the app list into arguments
  set -- ${APPS}
fi

# every requested app is tested even if an earlier one fails, so a single run reports every problem
failed=()
for app in "$@"; do
  if ! run_app "${app}"; then
    failed+=("${app}")
  fi
done

if [ ${#failed[@]} -gt 0 ]; then
  log_error "failed: ${failed[*]}"
  exit 1
fi
log_info "all tests passed: $*"
