<img src="https://www.ga4gh.org/wp-content/themes/ga4gh/dist/assets/svg/logos/logo-full-color.svg" alt="GA4GH Logo" style="width: 400px;"/>

# GA4GH Reference Cloud (Refcloud)

Reference implementation suite of multiple GA4GH standards working in tandem, designed to be applicable to a variety of use cases and workflows.

## Live Production Instance

The GA4GH Tech Team maintains a live production instance of the reference cloud at [https://refcloud.ga4gh.org](https://refcloud.ga4gh.org), which serves datasets sourced from the [AWS Registry of Open Data](https://registry.opendata.aws/) and other sources. Please feel free to register a researcher account, request access to datasets, and begin exploring cloud-based genomics via GA4GH Standards. We provide a documentation site at [https://docs.refcloud.ga4gh.org](https://docs.refcloud.ga4gh.org) to help you get started with the reference cloud.

## Project Planning and Documentation

Please see the [documentation page](./docs) for high-level design decisions, ADRs, roadmap, and milestones.

## For Developers and Administrators

This multi-app repo contains the following apps/components:

* [`apps/core-api`](./apps/core-api/) - core backend app implementing multiple GA4GH APIs
* [`apps/researcher-ui`](./apps/researcher-ui/) - researcher UI for profile registration, data access requests, browsing datasets, etc.
* [`apps/admin-cli`](./apps/admin-cli/) - administrative CLI for dataset registration, onboarding data, processing data access requests, etc.
* [`apps/docs`](./apps/docs/) - public documentation site

The refcloud also includes the following dependency services (run via docker / docker-compose). Expected config for each service when running locally is included in `deploy/local/`

* Ory Kratos ([`deploy/local/ory/kratos`](./deploy/local/ory/kratos)) - manages researcher identities
* Ory Hydra ([`deploy/local/ory/hydra`](./deploy/local/ory/hydra)) - provisions GA4GH Passport / OAuth2.0 tokens

We include configuration for the following deployment contexts:

* [`deploy/local`](./deploy/local/) - local deployment of the refcloud on your machine
* [`deploy/helm`](./deploy/helm/) - helm chart for deploying the refcloud in a kubernetes cluster

We also include resources for running workflows as part of the reference cloud installation:

* [`compute/images/nextflow`](./compute/images/nextflow/) - specialized Nextflow container image that runs workflows for the refcloud
* [`compute/workflows`](./compute/workflows/) - small, proof-of-concept workflows bundled with the refcloud for testing

### Getting Started

To run the reference cloud locally, you will need the following tools installed on your machine. The suggested commands for installing each tool on macOS are provided. The actual installation commands for your machine may be different.

| Requirement | Install (macOS) |
|---|---|
| Docker Desktop | visit [docs.docker.com](https://docs.docker.com/desktop/setup/install/mac-install/) and follow instructions |
| git 2+ | `brew install git` (or install via the Xcode Command Line Tools) |
| PostgreSQL 18+ | `brew install postgresql@18` |
| Liquibase 4.x | `brew install liquibase` |
| SDKMAN | visit [sdkman.io](https://sdkman.io) and follow instructions |
| Java 25+ | Install through sdkman using `sdk install java 25.0.3-amzn` then activate with `sdk use java 25.0.3-amzn` |
| Gradle 9+ | Install through sdkman using `sdk install gradle 9.5.1` |
| Node Version Manager (nvm) | visit [nodejs.org](https://nodejs.org/en/download) and follow instructions |
| Node.js v24+ | Install through nvm using `nvm install v24.15.0` then activate with `nvm use v24.15.0` |
| uv 0.11+ | `brew install uv` |
| Nextflow launcher (optional: compute) | `curl -s https://get.nextflow.io \| bash`, followed by `chmod +x nextflow && mv nextflow ~/.local/bin/`, and finally `rehash`. **NOTE:** Do not use `brew install nextflow` as Homebrew's build cannot run the pinned version |
| ory hydra client v26+ | `brew install ory-hydra` |
| ory kratos client v26+ | `brew install ory/tap/kratos` |
| kubectl v1.36+ | `brew install kubectl` |
| minikube v1.38+ | `brew install minikube` |
| helm v4.2+ | `brew install helm` |
| mkcert v1.4.4+ | `brew install mkcert` |
| caddy v2.11+ | `brew install caddy` then `brew services start caddy` |

### Initial Setup

In order to run the reference cloud, you will first need to perform initial setup of local resources, including:

* create databases and roles 
* create OAuth 2.0 client(s)
* load dependencies
* create reference datasets and onboard data

Run `./scripts/refcloud-setup.sh` to perform all setup steps (safe to re-run), or add `--reset` to start fresh.

### Running the Reference Cloud natively

When running the refcloud natively, all apps in the `apps/` folder will run directly on your machine (without docker). All apps will be run in dev mode so that code changes are reflected automatically (without having to restart the app).

All dependency services (i.e. Ory Kratos, Ory, Hydra, etc.) will be run via docker-compose.

To start all services in native mode, run `./scripts/refcloud-run-native.sh`. Follow the links provided in the terminal to access the various services.

Native mode can also run workflows (WES and TES) when Nextflow is installed: see [compute in native mode](./deploy/local/README.md#compute-native-mode).

### Running the Reference Cloud via Helm

When running the refcloud via helm, all services will be run through a helm chart rather than through the source code in the `apps/` folder.

To start all services in helm mode, run `./scripts/refcloud-run-helm.sh` (`--down` to uninstall). See [`deploy/helm/README.md`](./deploy/helm/README.md) for details.

Native and helm mode both use port 443, so only one can run at a time.

### Testing

See the [testing guide](./docs/TESTING.md) for the unit, integration and journey tests, and how to run them (`./scripts/refcloud-test.sh` runs every app's tests).

## Contributing

If you are interested in helping us build the reference cloud, please see the documentation on [how to contribute](./docs/CONTRIBUTING.md).

For general inquiries and to stay up-to-date with reference cloud development, please join the `#reference-cloud` channel in the GA4GH Slack Workspace.

## AI Disclosure

Artificial intelligence tools, including large language models (LLMs), were used in the development of this project to support clarifying technical concepts and generating code snippets. These tools served as an aid for idea refinement, debugging, and testing of the program. All AI-generated code was thoroughly reviewed, verified for correctness, and fully understood before being incorporated into this work. Responsibility for all final decisions, interpretations, and implementations remains solely with the contributors.
