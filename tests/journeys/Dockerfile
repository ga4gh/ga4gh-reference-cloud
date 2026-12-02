# The journey tests' image (spec 0016, Task 5): the suite, Playwright's browsers, and kubectl for the admin's steps. The
# chart runs it with `helm test` (templates/tests/journey-tests.yaml). Built with the lockstep tag by
# scripts/refcloud-run-helm.sh and CI (.github/workflows/push-docker-image-journey-tests.yml).

ARG TARGETARCH

# kubectl, checked against its release checksums (dl.k8s.io/release/<version>/bin/linux/<arch>/kubectl.sha256). within
# one minor version of the clusters (minikube and EKS run 1.35)
FROM scratch AS kubectl-amd64
ADD --checksum=sha256:c49a28f1f4efc4d475ed05f47f2ce8e563bf7bef69ed77fe1b924ea6d83b6327 --chmod=755 \
    https://dl.k8s.io/release/v1.35.10/bin/linux/amd64/kubectl /kubectl

FROM scratch AS kubectl-arm64
ADD --checksum=sha256:283f1be6a46b3695b625e25030106b8ffe18bd0d3a900f5b65c259ca407f04f5 --chmod=755 \
    https://dl.k8s.io/release/v1.35.10/bin/linux/arm64/kubectl /kubectl

# this architecture's kubectl stage, not an image to pull (so it has no tag)
# hadolint ignore=DL3006
FROM kubectl-${TARGETARCH} AS kubectl

# the image's browsers match @playwright/test's version in package.json: bump both together

FROM mcr.microsoft.com/playwright:v1.65.1-noble@sha256:1507cbfc550a63a6b7396791ca4f00df17beb56342d2447b3f106c306f525579

COPY --from=kubectl /kubectl /usr/local/bin/kubectl

WORKDIR /app

# the base image has the browsers (PLAYWRIGHT_BROWSERS_PATH=/ms-playwright), so npm installs none. only
# @playwright/test: the development tools (eslint, prettier, typescript) are devDependencies
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund && npm cache clean --force

COPY tsconfig.json playwright.config.ts ./
COPY src ./src
COPY journeys ./journeys

# a numeric user, so the chart's runAsNonRoot can check it. it writes only to /tmp (HOME, Playwright's output), which
# the chart mounts
USER 10001:10001
ENV HOME=/tmp REFCLOUD_JOURNEY_OUTPUT_DIR=/tmp/test-results

ENTRYPOINT ["/app/node_modules/.bin/playwright", "test"]
