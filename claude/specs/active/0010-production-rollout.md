# Feature Spec: Production rollout for the end of 2026

**Branch:** none: deployed from the `v0.2.0` tag on 2026-12-10, recorded on `ja-archive-specs`

**Linked GitHub Issue:** _TBD_

**Target:** in production **before the end of 2026**. The last working day before the break is **December 18th, 2026**, so aim to deploy by **December 14th–16th**, leaving time to watch production and fix problems before the break.

## Objective

Bring production (https://refcloud.ga4gh.org, on EKS Auto Mode) up to date in **one update**: everything merged since the current production release, in a single release tag and `helm upgrade`. Production is updated once, at the end, rather than after each branch.

**Done when:**

* production runs the new release;
* researchers can register, log in, get a passport token, request dataset access and use the GA4GH APIs as before;
* compute is available in production (if it made the cut, see Task 1): a researcher with approved visas can run the bundled demo through WES on the production compute platform;
* the post-deploy checks (Task 6) pass, and someone has watched production for at least a day before the break.

## Context

**What the release includes** (as of 2026-11-16; finalized in Task 1):

* **Compute, stage 1** ([spec 0008](../archive/0008-add-compute-wes-tes.md)): WES and TES APIs, Compute Platforms, the visa admin commands, and the researcher UI's compute pages. Its database migrations include **converting every timestamp column to UTC `timestamptz`**, whose production notes are under spec 0008's Decisions (Task 2).
* **Deployment hardening** ([issue 58](https://github.com/ga4gh/ga4gh-reference-cloud/issues/58)):
  * every Service is ClusterIP, and the ALB targets pod IPs;
  * NetworkPolicies, which need policy enforcement on in the cluster;
  * Kratos and Hydra run without dev mode, with Ory usage reports off;
  * **Kratos upgraded to `v26.2.0`**, in step with Hydra, with one-step registration;
  * Kratos logs at `info`.
* **The year-end compute work, as it lands** ([milestones](../../../docs/milestones/2026-12-18-Compute-Milestones.md)):
  * stage 2 (Nextflow + Funnel on Kubernetes, [spec 0011](../archive/0011-add-compute-nextflow-funnel-kubernetes.md)). Its compute namespace, Funnel and demo platform were **local only** then; the AWS platform (below) brings the namespace and Funnel to AWS, with a platform of its own. What does reach production:
    * core-api runs as its own ServiceAccount (`refcloud-api`) instead of the namespace's default, and with the **`Recreate` strategy**: every deploy or restart has a short gap (about 40 seconds) with no API, never two core-apis at once;
    * a Liquibase migration adds `compute_run.engine_job_uid` (nullable, with a check that a run has at most one engine identity; it has a rollback);
    * the compute connections file is mounted into core-api and the admin CLI; production's is empty (compute off) unless the AWS platform ships;
    * the core-api and admin CLI images build from the repo root (they bundle `compute/workflows/`), and core-api's includes `git`. CI's image workflow takes a Dockerfile path for them;
    * a new image, `refcloud-nextflow`, pushed by `push-docker-image-nextflow.yml` to an ECR repository of the same name (Task 2);
    * core-api's TES API refuses tag keys starting with `_` (Funnel acts on them);
  * stage 3 (S3 storage, [spec 0012](../archive/0012-add-compute-s3-storage.md)). RustFS, its setup Job, its data claim and its three Secrets are **local only** (`cloudEnvironment: local`), so production gets none of them; production uses Amazon S3 through the AWS platform's connection. What does reach production:
    * core-api's AWS SDK, upgraded from 2.25.15 to 2.57.8 through its BOM, with the JDK-based `url-connection-client` instead of Apache's (whose `httpcore5`, pinned by Spring Boot, had HIGH CVEs), plus the `sts` module. DRS's S3 reads use it too (checked against the public 1000 Genomes bucket);
    * new `s3` connection settings, and core-api's run storage layer. There's no schema migration: `compute_run.run_directory` and `workflow_path` hold `s3://` locations for S3 runs;
    * startup refuses an S3 connection whose runs could outlive their storage credentials. With AWS's one-hour limit, `max-run-duration-seconds` can be at most 3180 (45 minutes, 2700, is planned);
    * the `refcloud-nextflow` image adds nf-amazon 3.12.1, `curl`, and the S3 launcher `refcloud-run-s3`;
    * WES refuses `s3://` values in `workflow_params`;
    * Funnel 0.12.3 (in production only with the AWS platform);
  * the compute platform on AWS (EKS, [spec 0013](../archive/0013-add-compute-aws-platform.md)), **built and passed end to end on staging (2026-11-26)**. The chart runs compute on AWS from a block of values (`ga4gh.referenceCloud.compute.aws`), on AWS resources the infra repo's Terraform created for staging and production alike (Task 2). The platform is `nextflow-aws-us-east-2` ("Nextflow on AWS (us-east-2)"). What else reaches production:
    * core-api: the Nextflow Jobs' node selector, tolerations and SELinux level (connection settings), the run storage endpoint's name pinned in each Job's `/etc/hosts`, and STS requests that go to the connection's `sts-endpoint` or AWS's own, never to the storage endpoint;
    * the chart: the compute namespace's name as a value; Funnel on AWS (Pod Identity, no keys); workers that reserve their executors' CPU and memory; policies that work under EKS's policy agent;
    * the demo script works against any deployment (`REFCLOUD_DEMO_BASE_URL`), and tries `nextflow-aws-us-east-2`;
  * the researcher UI's My Runs page;
  * the testing framework ([spec 0016](../archive/0016-add-testing-framework.md)): `refcloud user delete` in the admin CLI, which also revokes the user's Hydra sessions, so Hydra's network policy now admits the admin CLI pod on its admin port, as Kratos's does (no values change); core-api's hourly sweep of run files whose rows are gone; and the journey tests, run during the rollout;
  * the admin CLI ([spec 0015](../archive/0015-improve-admin-cli.md)): `dataset curated list|init|onboard` replace `dataset init` and `dataset onboard`, and `visa list-requests` shows each requester's email and name from Kratos's admin API. The chart sets the admin CLI's `KRATOS_ADMIN_URL`, and Kratos's network policy now admits the admin CLI pod on the admin port (no values change);
  * the docs update.

**What changes for users:** everyone logs in again once after the deploy (Hydra's cookie names change when it leaves dev mode). Accounts and passwords are kept: the Kratos upgrade was tested from `v0.9.0-alpha.2` with existing accounts and sessions, locally and then on staging's RDS (spec 0013, Task 3). Datasets and visas get their snake-case IDs (Task 6), e.g. `ga4gh_visa:aws_opendata_registry_1000_genomes`, and existing approvals move with them.

**Rehearsed on staging (2026-11-24, spec 0013, Task 3).** Staging went from the old chart to the current one with the steps below, and found what production would hit too. Those findings are written into the tasks below, marked "(staging)".

Production details (account IDs, CIDRs, ARNs, secret values) stay in the private values repo and the Terraform repo, never in this public repo.

## Engineering Tasks

### Task 1: Scope and release candidate (by December 11th)

* **Go/no-go on compute:** decide which year-end items ship.
  * If the AWS compute platform isn't ready and tested by December 11th, ship without it. Compute's APIs deploy, but no production platform is registered or enabled (the platforms page shows none).
  * Record what ships under Decisions.
* Merge every included branch into `main`, and check that `main` passes CI.
* **Rehearse in minikube (helm mode)** with the exact commit that will be tagged:
  * a fresh `./scripts/refcloud-setup.sh --reset`, then `./scripts/refcloud-run-helm.sh`;
  * the end-to-end checks of Task 6, as far as they apply locally.
* Cut the lockstep release tag (e.g. `v0.2.0`), and check that CI pushed every image to ECR under that tag.

**Decisions (Task 1):**

1. **Compute ships** (the user, 2026-12-10). The AWS platform passed staging end to end, and so did `v0.2.0`'s journeys (2026-12-10). Production mirrors staging.
2. **The release is `v0.2.0`,** tagged on `develop`'s merge of the docs refresh (PR #74): the commit rehearsed in local helm mode and deployed to staging. Two changes to the plan above:
   * **the tag went on `develop`'s commit, and `main` follows `develop` after the rollout,** rather than merging into `main` first. A tag on a merge commit in `main` would be outside `develop`'s history, so `git describe` there would keep counting from `v0.1.0`;
   * **CI builds images only on pushes to `develop`, and a tag push builds nothing.** No image has its tag built in (it's only a label in ECR), so `v0.2.0` was added in ECR to the images CI had already built for that commit (`batch-get-image`, then `put-image`), in all eight repositories, each checked against its `sha-` tag's digest. Staging and production ran exactly what CI built.
3. **Staging first:** `v0.2.0` went to staging, and its journeys passed (`helm test`), before production.

### Task 2: Infrastructure (Terraform)

Cluster-wide changes, in the Terraform repo, prepared ahead and applied as part of the rollout:

* **Network policy enforcement. Done 2026-11-20** (spec 0013, Task 1), for the whole shared cluster; no other namespace had policies. Staging showed it enforces, and that kubelet probes still get through (staging). Kept for reference: add the `amazon-vpc-cni` ConfigMap in `kube-system` with `enable-network-policy-controller: "true"`, through the Kubernetes provider ([AWS: Use Network Policies with EKS Auto Mode](https://docs.aws.amazon.com/eks/latest/userguide/auto-net-pol.html)). It applies to the whole cluster:
  * first, check whether it already exists (`kubectl -n kube-system get cm amazon-vpc-cni -o yaml`);
  * list other apps' policies (`kubectl get networkpolicy -A`): any outside the refcloud's namespace start being enforced too, so check they allow what those apps need;
  * keep the NodeClass default (`networkPolicy: DefaultAllow`).
* **Compute on AWS. Done 2026-11-25** (spec 0013, Tasks 4 and 6), for staging and production alike, so production's resources already exist, unused until the rollout. In the infra repo's Terraform:
  * `foundation`: an S3 gateway endpoint on the VPC's route tables, and the `ebs-gp3` StorageClass (encrypted gp3, `WaitForFirstConsumer`) for task workspaces and Funnel's database;
  * `reference-cloud`, per environment:
    * a run bucket (public access blocked, encrypted, TLS only; runs' files expire after 30 days);
    * three roles through EKS Pod Identity (no keys anywhere): core-api's, the run role (trusting only core-api's; each run's session narrowed to its prefix by core-api, for at most an hour), and Funnel's workers'. Their Pod Identity associations name the release namespace's `refcloud-api` and the compute namespace's `funnel-worker`;
    * an Auto Mode node pool for compute pods (tainted, on-demand `c`/`m` instances up to `xlarge`, removed 5 minutes empty), capped at 16 vCPU / 64 GiB for production. A shared node class keeps them in the private subnets, tagged `Project`/`Component`;
  * compute's private S3 endpoint, shared by both environments: an interface endpoint at fixed addresses, whose policy admits only the run buckets and the compute roles, and the buckets refuse the run and worker roles anywhere else. Workflow pods reach it with no DNS.

  Not built: a refcloud-only budget. It needs a cost-allocation tag only the Organization's payer account can activate; the node pools' caps bound the cost, and the account-wide budget stays (spec 0013, Task 4).
* **Logs:** check where the cluster's pod logs go and how long they're kept, and set a retention period.
* **The `refcloud-nextflow` and `refcloud-setup` ECR repositories. Done 2026-11-20** (spec 0013, Task 1). `refcloud-setup` is the setup Jobs' image (spec 0013, Task 2), which every deploy runs.

**Decisions (Task 2):**

4. **Log retention:** not changed in this rollout, tracked privately.

### Task 3: Production values and secrets

In the private values repo, write production's values as staging's (staging):

* **Deploy from this repo's chart** (`deploy/helm/charts/app`), with `--kube-context`, `--namespace`, `--wait` and `--timeout 10m`, as the values repo's README does for staging. Production's section there still points at the old chart repo.
* `image.registry`, `image.tag` (the release tag) and `image.pullPolicy: IfNotPresent`. No pull secrets: the nodes pull from ECR with their own IAM role.
* **`networkPolicy.ingressFrom`: required on AWS.** Without it the chart fails to render. Set it to the VPC's public subnets, where the internet-facing ALB sits, not the whole VPC: pods get VPC addresses, so the whole VPC would let every pod in the cluster in (staging).
* **Service-info:** one shared `ga4gh.referenceCloud.serviceInfo` block (`idSuffix`, `environmentName`, `environment`, `organization`, `contactUrl`, `documentationUrl`), for every service. The chart refuses the old per-service `drs.serviceInfo`, `serviceRegistry.serviceInfo` and `compute.serviceInfo`, which production's values still have (staging).
* Drop `replicaCount`, `livenessProbe` and `readinessProbe`, which the chart doesn't read.
* **Secrets:** the setup Jobs check and create the chart's Secrets on every deploy (spec 0013, Task 2). The first deploy also needs `refcloud-db-bootstrap` (Task 4). **And by hand, once, for the journey tests:** `refcloud-journey-tests` (keys `email`, `password`: the team's test mailbox, never committed, and its refcloud password), which only `helm test` reads and which the setup Jobs never create (spec 0016; `deploy/helm/README.md`, Journey tests on AWS). Create it in production's namespace before running the journeys.
* **Compute** (if it ships): the same block as staging's (spec 0013, Task 8), with production's own values from the infra repo's `terraform output compute` (production's entry):
  * `ga4gh.referenceCloud.compute.namespace`: production's compute namespace, as the Terraform's `compute_environments` names it (its Pod Identity association names it);
  * `storageClass: ebs-gp3`;
  * `nodeSelector` and `tolerations`: production's compute node pool (`refcloud.ga4gh.org/compute`, value `prod`, effect `NoSchedule`);
  * `aws`: `bucket`, `region`, `runRoleArn`, `s3Endpoint` and `s3EndpointIps` from the output. The engine's size and the limits stay at the chart's defaults, as staging's (decided 2026-11-26: production mirrors staging to start with; its node pool allows more);
  * no connections of its own, no Secrets: core-api and Funnel's workers use Pod Identity. Compute's service-info comes from the shared `serviceInfo` block, and the auth instructions URL follows from `baseURL`.

  Written into production's values file at the rollout, together with the switch to this chart, not before (spec 0013, Task 9).
* Any value or Secret the year-end specs add. Check each spec's production notes, and `deploy/helm/README.md` (Remote Deployment).

**Decisions (Task 3):**

5. **Production's values were rewritten as staging's** (2026-12-10, in the private values repo): this chart, the release tag, `ingressFrom` on the public subnets, the compute block from the Terraform's production entry, and the old chart's keys dropped. The shared service-info uses the ID suffix `prod`, the environment `prod` and the name "Production Environment". So DRS's ID changed from `org.ga4gh.refcloud.drs` to `org.ga4gh.refcloud.drs.prod`, like every other service's, and its environment from `production` to `prod`. Rendered before the deploy, they give the same 53 resources as staging's, differing only in names, the hostname, the certificate and the compute pods' SELinux level.
6. **The journey tests' Secret** was created in production's namespace before the deploy.

### Task 4: Before deploying

* **Read-only checks** (staging; the commands are in spec 0013, Task 3, decision 8):
  * how the release was applied (`kubectl get deploy -o json --show-managed-fields`): `helm/Apply` means server-side;
  * each Secret's keys (names only);
  * the old chart's connection strings, which name each database after its Secret's `username`, as the current chart does;
  * the databases, their owners and the roles (`\l`, `\du`);
  * that the master user has `ADMIN` on the refcloud's roles (`pg_has_role(current_user, <role>, 'MEMBER WITH ADMIN OPTION')`). The bootstrap needs it to grant them to `refcloud_admin`.
* **Snapshots** of the production databases: the refcloud database, Kratos and Hydra. Note the snapshot IDs privately; they're the rollback point. If the RDS instance is shared with other projects (staging's is), the snapshot covers them too. Rolling back then means restoring it as a new instance and copying the refcloud's databases back, not restoring over the live instance (staging).
* **The bootstrap login:** copy the RDS master user's login from Secrets Manager into `refcloud-db-bootstrap` (`deploy/helm/README.md`, "The bootstrap login"). The first deploy's `setup-predeploy` uses it to create `refcloud_admin` and `refcloud-db-admin` (spec 0013, Task 2, decision 4).
* **A dry run:** `helm upgrade ... --dry-run=server`, after the `Recreate` patch (Task 5). It simulates Helm 4's server-side apply without changing anything.
* **The UTC migration's checks** (spec 0008, Decisions (Task 2), production rollout notes):
  * run `SHOW timezone;`;
  * look at the visa rows' `current_status_at` (approvals were made with raw SQL, possibly with hand-typed local times), and fix outliers before upgrading.
* **Announce** a short maintenance window: migrations run before the new pods start, and everyone logs in again once.
* **Rollback plan:**
  * the previous release tag with its values, plus restoring the snapshots (the Kratos, timestamp and dataset ID migrations aren't reversible in place);
  * if only network policies cause trouble, `--set networkPolicy.enabled=false`.

**Decisions (Task 4):**

7. **The read-only checks passed (2026-12-10):**
   * the Secrets were as staging's before its first deploy on this chart: all there but Data Connect's reader's and `refcloud-db-admin`, which setup creates;
   * the master user has `ADMIN` on the app roles;
   * the database's time zone is UTC, and the visa timestamps needed no fixes.
8. **No maintenance notice** (the user's choice). A snapshot of the production instance came first (its ID is kept privately), then the `Recreate` patch, and the server-side dry run passed.

### Task 5: Deploy

* Apply Task 2's Terraform changes. Policy enforcement has no effect on the refcloud until its policies exist.
* `helm upgrade` with the release tag and the production values. The pre-upgrade hooks run `setup-predeploy` first, then the migrations (Liquibase, Kratos `v26.2.0`, Hydra); watch them finish. `setup-postdeploy` runs after the install. Their logs (`kubectl logs job/setup-predeploy`, `kubectl logs job/setup-postdeploy --all-containers`) should show, as staging's did:
  * the bootstrap: `refcloud_admin`, `refcloud-db-admin`, Data Connect's `data_connect_reader` role and its Secret created, and the app roles granted to `refcloud_admin`;
  * the Hydra client's redirect URIs updated: a client made for the old chart has others;
  * `refcloud seed` run. core-api's old pod stops before its new one starts (`Recreate`), so the API is down until the new pod is ready.
* **Before `helm upgrade`, switch core-api's Deployment to `Recreate` once** (spec 0011, Task 8). Production's Deployment was created with rolling updates, and Kubernetes filled in their default settings, which Helm's server-side apply can't remove, so the upgrade would be refused as invalid. Replacing the whole strategy restarts nothing:

  ```bash
  kubectl -n <namespace> patch deployment refcloud-api --type=json \
    -p '[{"op":"replace","path":"/spec/strategy","value":{"type":"Recreate"}}]'
  ```

  (`scripts/refcloud-run-helm.sh` does the same locally.)
* Helm 4 applies changes server-side: if anything in the release was changed by hand with `kubectl`, the upgrade refuses to overwrite it (a conflict). Check what changed and why before using `--force-conflicts`.
* Wait for every deployment to be ready.

**Decisions (Task 5):**

9. **Deployed 2026-12-10,** from the old chart (revision 11, from 2026-09-23) to this chart at `v0.2.0` (revision 12), in one `helm upgrade`. The hooks ran as on staging:
   * `setup-predeploy`'s bootstrap created `refcloud_admin`, `refcloud-db-admin`, and `data_connect_reader` with its Secret;
   * the migrations: Liquibase, Kratos `v0.9.0-alpha.2` to `v26.2.0`, and Hydra;
   * `setup-postdeploy` changed the Hydra client's redirect URIs from the old chart's (`/passport`, `/drs`) to `/passport/callback`, then ran `refcloud seed`.

   Every pod came up ready. `refcloud-db-bootstrap` was deleted right after.

### Task 6: After deploying

* **The bootstrap login:** delete `refcloud-db-bootstrap`. If RDS rotates the master password (`aws secretsmanager describe-secret ... RotationEnabled`), rotate it once more to retire the copy. If not, leave it alone, since another project may use it (staging).
* **Data Connect:** `setup-postdeploy` runs `refcloud seed`, so existing table types pick up the UTC data model (spec 0008, Decisions (Task 2)). Check its log.
* **The datasets' and visas' IDs (staging):** production's still have the old dot-and-hyphen form, e.g. `aws.opendata.registry.1000-genomes`. The CLI only knows the snake-case IDs, and Data Connect can't register tables for the old ones (spec 0013, Task 3, decision 14):
  1. **rename them in place,** keeping every approval: the migration is in git (`git show d8c5faf:apps/admin-cli/migrations/0001-snake-case-dataset-ids.sql`). Run it from the helper pod as `refcloudapi`, with the password piped in on stdin, never in a command line. It's one transaction, and it skips datasets already renamed:

     ```sh
     kprod() { kubectl --context <prod context> --namespace <prod namespace> "$@"; }
     DB_HOST=$(aws rds describe-db-instances --db-instance-identifier <prod DB instance> --query 'DBInstances[0].Endpoint.Address' --output text)
     # as refcloudapi: the password on stdin's first line, then psql reads the SQL that follows
     refcloudapi_psql() {
       { kprod get secret refcloud-api-db-credentials -o jsonpath='{.data.password}' | base64 -d; echo; cat; } \
         | kprod exec -i deploy/<helper pod> -- bash -c 'IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -h "$1" -U refcloudapi -d refcloudapi -v ON_ERROR_STOP=1' _ "$DB_HOST"
     }
     echo "SELECT id FROM dataset ORDER BY 1; SELECT id, dataset_id FROM passport_visa ORDER BY 1;" | refcloudapi_psql   # before: old IDs
     git show d8c5faf:apps/admin-cli/migrations/0001-snake-case-dataset-ids.sql | refcloudapi_psql                        # NOTICE: migrated ... -> ...
     echo "SELECT id FROM dataset ORDER BY 1; SELECT visa_id, count(*) FROM passport_user_visa_assertion GROUP BY 1;" | refcloudapi_psql  # after
     ```

  2. **re-onboard both datasets,** so they get Data Connect tables and appear on the Explore Data page: `refcloud dataset reset -d <id> --yes`, then `refcloud dataset curated onboard -d <id>` (spec 0015 renamed it), in the admin CLI pod, for `aws_opendata_registry_1000_genomes` and `ga4gh_refget_sequences_v2_conformance`. Onboarding is slow: run it in the pod with `nohup`, logging to `/tmp`. `refcloud dataset curated list` then shows both as `onboarded`.
* **Remove the helper pod** once the dataset steps are done: the admin CLI pod replaces it (spec 0013, Task 3, decision 3).
* **Deployment checks:**
  * every pod is ready and stays ready;
  * `kubectl get svc` shows only ClusterIP Services;
  * `kubectl get networkpolicy` lists the refcloud's policies;
  * from a throwaway pod, the Kratos and Hydra admin APIs time out (`deploy/helm/README.md`, Network Policies). Only the admin CLI pod reaches Kratos's;
  * the service registry lists every service, with health, each with production's ID suffix, environment name and the release tag as version.
* **Compute** (if it ships): register the platform as staging did (spec 0013, Task 8; the commands are in `deploy/helm/README.md`, Compute on AWS). Register and enable `nextflow-aws-us-east-2`, "Nextflow on AWS (us-east-2)", on the connection `nextflow-funnel-kubernetes-aws`, with a monthly cap of 10 core-hours per researcher and `drs-checksum` on its allowlist. Its WES service-info should report it healthy.
* **The journey tests** (spec 0016), once the datasets are re-onboarded and the compute platform is enabled. They need both: they use 1000 Genomes by its new ID, and the compute journey is skipped (saying so) without a healthy platform that allowlists `drs-checksum`. Create the Secret `refcloud-journey-tests` first, once (Task 3), then:

  ```sh
  helm --kube-context <prod context> -n <prod namespace> test <prod release> --logs --timeout 20m
  ```

  Both journeys should pass: data access, and compute on `nextflow-aws-us-east-2` (on staging, 2.0 min, of about 3 in all). Between them, they cover what this task checked by hand before:
  * registering, logging in and out, and the passport;
  * requesting access, and the admin approving, denying and revoking it through the admin CLI (which shows its requesters' names, so it reaches Kratos's admin API);
  * DRS, Data Connect, refget and the service registry, with and without a passport;
  * a run of `drs-checksum` through WES, followed on its page, its report downloaded and checked against DRS, and a second run cancelled.

  The test users are deleted at the end. **If a journey fails:**
  1. read the report (`kubectl logs refcloud-journey-tests`): each failure names its step. Screenshots stay in the finished pod, so the log is all there is;
  2. check no test user was left: `kubectl exec deploy/refcloud-admin-cli -- refcloud user delete --email <the account> --if-exists -y`, for the account and its `+denied` plus-address ("nothing to delete" when the cleanup worked);
  3. run `helm test` once more, in case it was transient (e.g. compute nodes still starting);
  4. if it fails again, it's a real problem. Find which part of the deployment the failing step reached, and decide whether to fix forward or roll back (the rollback plan, Task 4).
* **By hand, what the journeys don't check:**
  * on the Explore Data page, both datasets and the platform table load;
  * the compute run's files were under its own prefix in production's bucket. Check soon after the journeys: core-api's sweep deletes them about an hour after the test user is deleted;
  * the compute nodes come and go (`kubectl get nodes -l refcloud.ga4gh.org/compute=prod`: none some 10 minutes after the last run), tagged `Project=reference-cloud` and `Component=compute`;
  * the kill switch: `refcloud compute-platform disable` hides the platform (its WES service-info `404`); enable it again.
* **Docs:** the docs site says compute is available in production (today it says local only), and describes the production platform.

**Decisions (Task 6):**

10. **The dataset and visa IDs were renamed in place** with the migration, from the helper pod, keeping every approval. Then the helper pod was removed.
11. **Production never had the refget conformance dataset** (staging did). It was added with `dataset curated init`, then both datasets were onboarded. The journeys need it: their open-data step reads its sequences through Data Connect.
12. **The deployment checks pass:** ClusterIP Services only; the release namespace's six policies and the compute namespace's four; Kratos's and Hydra's admin APIs time out from throwaway pods; and the service registry lists every service with a `.prod` ID and `v0.2.0` as its version.
13. **Compute:** `nextflow-aws-us-east-2` was registered as on staging (10 core-hours a month per researcher, `drs-checksum` on its allowlist) and enabled. Its WES service-info reports it healthy.
14. **The journeys pass in production,** and so do the checks by hand: Explore Data, the run's files under their own prefix, the compute nodes gone afterwards, and the kill switch.
15. **Docs:** the docs refresh (PR #74) already says compute is available in production, with access by approval, and the WES demo names the production platform.

### Task 7: Over the break (by December 18th)

* Watch production for at least a day after the deploy: errors, pod restarts, costs.
* **Compute over the break:** keep platform access approval-only, approve nothing while nobody is watching, and know the kill switch: `refcloud compute-platform disable` in the admin CLI pod.
* Write down where things stand: what shipped, the snapshot IDs (privately), and the rollback steps.

**Decisions (Task 7):**

## Future Directions

* ~~A staging environment (a second namespace or cluster with production-like settings), so a rollout like this one is rehearsed against AWS rather than only minikube.~~ Done: staging, a namespace on the same cluster, runs the current chart and rehearsed this rollout (spec 0013, Task 3, 2026-11-24).
