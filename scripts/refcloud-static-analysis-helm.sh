#!/usr/bin/env bash

# Static analysis for the helm chart (deploy/helm/charts/app), rendered twice: with its default (local) values, and
# with sample AWS values (deploy/helm/static-analysis/aws-values.yaml: cloudEnvironment aws with compute on).
# Every tool runs from a pinned docker image (version + digest), so the only requirement is Docker, and
# local runs match CI (.github/workflows/static-analysis-helm.yml), which calls this script.
#
#   ./scripts/refcloud-static-analysis-helm.sh                run all checks
#   ./scripts/refcloud-static-analysis-helm.sh <check>...     run specific checks:
#       lint          helm lint --strict (chart structure, template errors), with each set of values
#       kubeconform   render the chart (helm template) with each set of values and validate every resource
#                     against the kubernetes API schemas, including the helm hook Jobs
#       trivy-config  scan for security misconfigurations (HIGH/CRITICAL), both the chart and its rendered
#                     manifests (trivy's chart mode skips helm hooks, so the migration Jobs are only in the
#                     rendered scan); ignores: deploy/helm/.trivyignore.yaml
#       shellcheck    lint the setup Jobs' script (deploy/helm/setup/refcloud-setup, bash) with shellcheck's
#                     default checks. Its Dockerfile is checked with the others, by
#                     scripts/refcloud-static-analysis-deploy-local.sh
#
# Written for bash 3.2 (macOS) as well as CI, so it avoids zsh and bash 4 features. Run from the repo root.

set -uo pipefail

# ##############################
# PINNED TOOL IMAGES (bump version and digest together; TRIVY_IMAGE is also pinned in
# scripts/refcloud-static-analysis-deploy-local.sh and apps/{admin-cli,core-api}/scripts/audit-deps.sh)
# ##############################

HELM_IMAGE="alpine/helm:4.3.1@sha256:e3f8d5c462d75470fbb1fce79ad5c20063657096d1f98c0fcea869e2600e2e5e"
KUBECONFORM_IMAGE="ghcr.io/yannh/kubeconform:v0.8.0@sha256:faffaf43f95aa6425306e1ab8d6fcad72acb9049158f38e574c085ea1ec0f64e"
TRIVY_IMAGE="aquasec/trivy:0.76.2@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb"
SHELLCHECK_IMAGE="koalaman/shellcheck:v0.11.0@sha256:61862eba1fcf09a484ebcc6feea46f1782532571a34ed51fedf90dd25f925a8d"

HELM_DIR="deploy/helm"
CHART_DIR="${HELM_DIR}/charts/app"
# the setup Jobs' image: its script
SETUP_DIR="${HELM_DIR}/setup"
# image.tag is required by the chart; any value renders the same manifests
IMAGE_TAG="static-analysis"
# the sample AWS values, as the helm container sees them (deploy/helm is mounted at /helm)
AWS_VALUES="/helm/static-analysis/aws-values.yaml"
# kubernetes version whose API schemas kubeconform validates against (minikube's default)
KUBERNETES_VERSION="1.35.1"
# trivy's vulnerability db and checks bundle, reused between runs (outside the repo)
TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-${HOME}/.cache/trivy}"
# trivy runs as the calling user (not root) with the cache mounted at /cache, so cached files stay owned by the
# user and CI can save and restore them between runs (actions/cache)

# ##############################
# FUNCTIONS
# ##############################

log_info() {
  echo "[INFO] $1"
}

log_error() {
  echo "[ERROR] $1" >&2
}

# helm, with deploy/helm mounted read-only
helm() {
  docker run --rm -v "${PWD}/${HELM_DIR}:/helm:ro" -w /helm/charts/app "${HELM_IMAGE}" "$@"
}

# trivy, with deploy/helm mounted read-only and a persistent cache. reads stdin when given `-` paths
trivy() {
  mkdir -p "${TRIVY_CACHE_DIR}"
  docker run --rm -i -v "${PWD}/${HELM_DIR}:/helm:ro" --user "$(id -u):$(id -g)" -e HOME=/tmp -e TRIVY_CACHE_DIR=/cache -v "${TRIVY_CACHE_DIR}:/cache" \
    -w /helm/charts/app "${TRIVY_IMAGE}" "$@"
}

# render [values file]: the chart with its defaults, or with a values file (a path inside the helm container)
render() {
  if [ $# -gt 0 ]; then
    helm template refcloud . --set image.tag="${IMAGE_TAG}" -f "$1"
  else
    helm template refcloud . --set image.tag="${IMAGE_TAG}"
  fi
}

check_lint() {
  local failed=0
  log_info "linting ${CHART_DIR} (helm lint --strict), with its default values"
  helm lint . --strict --set image.tag="${IMAGE_TAG}" || failed=1
  log_info "linting ${CHART_DIR} (helm lint --strict), with the sample AWS values"
  helm lint . --strict --set image.tag="${IMAGE_TAG}" -f "${AWS_VALUES}" || failed=1
  return "${failed}"
}

check_kubeconform() {
  local failed=0 rendered
  log_info "validating rendered manifests against kubernetes ${KUBERNETES_VERSION} schemas (kubeconform), default values"
  rendered=$(render) || { log_error "helm template failed"; return 1; }
  printf '%s\n' "${rendered}" | docker run --rm -i "${KUBECONFORM_IMAGE}" \
    -strict -summary -kubernetes-version "${KUBERNETES_VERSION}" - || failed=1
  log_info "validating rendered manifests against kubernetes ${KUBERNETES_VERSION} schemas (kubeconform), sample AWS values"
  rendered=$(render "${AWS_VALUES}") || { log_error "helm template failed (sample AWS values)"; return 1; }
  printf '%s\n' "${rendered}" | docker run --rm -i "${KUBECONFORM_IMAGE}" \
    -strict -summary -kubernetes-version "${KUBERNETES_VERSION}" - || failed=1
  return "${failed}"
}

check_trivy_config() {
  local failed=0 rendered
  log_info "scanning ${CHART_DIR} for security misconfigurations (trivy config, HIGH/CRITICAL), default values"
  trivy config --quiet --exit-code 1 --severity HIGH,CRITICAL --helm-set image.tag="${IMAGE_TAG}" \
    --ignorefile /helm/.trivyignore.yaml . || failed=1
  log_info "scanning ${CHART_DIR} for security misconfigurations (trivy config, HIGH/CRITICAL), sample AWS values"
  trivy config --quiet --exit-code 1 --severity HIGH,CRITICAL --helm-set image.tag="${IMAGE_TAG}" \
    --helm-values "${AWS_VALUES}" --ignorefile /helm/.trivyignore.yaml . || failed=1

  # the chart scan above skips helm hooks (the migration and setup Jobs, the journey tests' test hooks), so they're
  # rendered and scanned here, each written to a file named after its template (helm's `# Source:` comments), so the
  # chart's path-scoped ignores apply to them too
  log_info "scanning the rendered helm hooks for security misconfigurations (trivy config, HIGH/CRITICAL)"
  rendered=$(render) || { log_error "helm template failed"; return 1; }
  local hooks
  hooks=$(mktemp -d)
  printf '%s\n' "${rendered}" | write_hooks "${hooks}"
  docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e TRIVY_CACHE_DIR=/cache -v "${TRIVY_CACHE_DIR}:/cache" \
    -v "${hooks}:/hooks:ro" -v "${PWD}/${HELM_DIR}:/helm:ro" "${TRIVY_IMAGE}" \
    config --quiet --exit-code 1 --severity HIGH,CRITICAL --ignorefile /helm/.trivyignore.yaml /hooks \
    || failed=1
  rm -rf "${hooks}"
  return "${failed}"
}

check_shellcheck() {
  log_info "linting ${SETUP_DIR}/refcloud-setup (shellcheck)"
  docker run --rm -v "${PWD}/${SETUP_DIR}:/setup:ro" "${SHELLCHECK_IMAGE}" /setup/refcloud-setup
}

# writes the rendered documents that are helm hooks into directory $1, each under its template's path in the chart
# (e.g. templates/tests/journey-tests.yaml, from helm's "# Source: app/templates/..." comment), so trivy's path-scoped
# ignores match them. documents start at `---` lines (helm template emits one before each); portable awk
write_hooks() {
  awk -v dir="$1" '
    function emit(   file, parent) {
      if (doc !~ /helm\.sh\/hook/ || source == "") return
      file = dir "/" source
      parent = file
      sub(/\/[^\/]*$/, "", parent)
      system("mkdir -p \"" parent "\"")
      printf "---\n%s", doc >> file
      close(file)
    }
    /^---/ { emit(); doc = ""; source = ""; next }
    /^# Source: / { source = substr($0, 11); sub(/^[^\/]*\//, "", source) }
    { doc = doc $0 "\n" }
    END { emit() }
  '
}

run_check() {
  case "$1" in
    lint) check_lint ;;
    kubeconform) check_kubeconform ;;
    trivy-config) check_trivy_config ;;
    shellcheck) check_shellcheck ;;
    *)
      log_error "unknown check: $1 (expected lint, kubeconform, trivy-config or shellcheck)"
      return 2
      ;;
  esac
}

# ##############################
# MAIN
# ##############################

if [ ! -f "${CHART_DIR}/Chart.yaml" ]; then
  log_error "run this script from the repo root"
  exit 2
fi

if [ $# -eq 0 ]; then
  set -- lint kubeconform trivy-config shellcheck
fi

# every requested check runs even if an earlier one fails, so a single run reports every problem
failed=()
for check in "$@"; do
  if ! run_check "${check}"; then
    failed+=("${check}")
  fi
done

if [ ${#failed[@]} -gt 0 ]; then
  log_error "failed checks: ${failed[*]}"
  exit 1
fi
log_info "all checks passed: $*"
