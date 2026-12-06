# Platform Installation Guide

> This guide explains what it means to install idp-concept. The platform is not one monolithic service: it is a CLI, a KCL framework, project definitions, optional developer-portal assets, optional Crossplane APIs, and GitOps-rendered output.

## What Gets Installed

| Layer | Required | Installed where | Purpose |
|---|---|---|---|
| `koncept` CLI | Yes | Developer machines, CI runners, Backstage backend runtime | Scaffold, validate, render, govern, and troubleshoot |
| KCL toolchain | Yes for local source builds; bundled in CI/container paths | Developer machines and CI images | Compile and render KCL source |
| Framework KCL package | Yes | This repo, or published OCI/module package when adopted | Shared schemas, templates, builders, and render procedures |
| Project definitions | Yes | Git repository under `projects/` or a consumer repo | Product-specific source of truth |
| GitOps output | Usually | ArgoCD/Flux/Helmfile deployment repository | Deploy rendered manifests/charts |
| Backstage assets | Optional but recommended | Existing or new Backstage instance | Self-service portal, catalog, scaffolder templates |
| Crossplane v2 APIs | Optional platform layer | Kubernetes cluster with Crossplane installed | Typed infrastructure self-service APIs |

## Installation Order

1. Install local and CI tooling.
2. Build or download the `koncept` CLI.
3. Validate a reference project.
4. Choose the default deployment output (`yaml`/`argocd` or `helmfile`).
5. Optionally install Backstage for self-service workflows.
6. Optionally install Crossplane v2 APIs for infrastructure control-plane workflows.

## 1. Install Local Tooling

Follow [../operations/TOOLING_SETUP.md](../operations/TOOLING_SETUP.md) for developer workstations and CI runners.

Minimum local path:

```bash
cd cmd/koncept
make build
mkdir -p ~/.local/bin
ln -sf "$(pwd)/bin/koncept" ~/.local/bin/koncept
koncept --help
```

For distribution through releases, checksums, and the container image, follow [../operations/CLI_DISTRIBUTION.md](../operations/CLI_DISTRIBUTION.md).

## 2. Validate The Platform Baseline

Run the CLI against the maintained reference project before onboarding a real team:

```bash
cd projects/erp_back
koncept doctor --factory pre_releases/manifests/dev/factory
koncept validate --factory pre_releases/manifests/dev/factory
koncept dry-run --factory pre_releases/manifests/dev/factory
koncept render argocd --factory pre_releases/manifests/dev/factory
koncept policy check --factory pre_releases/manifests/dev/factory
```

Run the broader verification suite when changing framework code:

```bash
./scripts/verify.sh
```

## 3. Install A Consumer Project

For a new project, use the CLI scaffold:

```bash
koncept init project "Orders API" \
  --owner payments-team \
  --git-repo https://github.com/example/orders-api \
  --image ghcr.io/example/orders-api \
  --version 1.0.0

koncept validate --factory projects/orders_api/pre_releases/manifests/dev/factory
koncept render argocd --factory projects/orders_api/pre_releases/manifests/dev/factory
```

For an existing project, keep the project source in Git and require these checks before merging environment or stack changes:

```bash
koncept validate --factory <factory>
koncept dry-run --factory <factory>
koncept policy check --factory <factory>
koncept golden check --factory <factory> --formats yaml,helmfile
```

## 4. Install The Deployment Path

Choose one default delivery path per team.

### ArgoCD / Plain YAML

```bash
koncept render argocd --factory <factory> --output output
```

Commit or publish the rendered manifests to the GitOps location watched by ArgoCD or Flux. Do not hand-edit rendered output; change KCL source and re-render.

### Helmfile

```bash
koncept render helmfile --factory <factory> --output output
```

This produces chart output plus `helmfile.yaml`. Use this path for Helm-native teams that already operate Helmfile release orchestration.

## 5. Install Backstage Self-Service

Backstage is optional, but it is the preferred interface for users who should not edit KCL directly. This repository provides Backstage assets under `backstage/`; it does not replace an organization's Backstage app lifecycle.

### Backstage Prerequisites

- An existing Backstage app, or a new Backstage app created from the official Backstage project template and committed with a lockfile.
- `koncept` available on the Backstage backend runtime `PATH`.
- Network access from the backend runtime to the project Git provider.
- Kubernetes access only if using the Kubernetes, ArgoCD, Crossplane, or ingestor plugins.
- Secrets supplied through environment variables or the organization's secret manager. Do not put tokens in template YAML or app config.

### Register The idp-concept Assets

Copy or package these assets into the Backstage app:

| Repo path | Backstage destination | Purpose |
|---|---|---|
| `backstage/catalog-info.yaml` | Catalog location | Catalog metadata for the platform assets |
| `backstage/plugins/koncept-actions/` | Backend plugin workspace/package | Custom scaffolder actions that call `koncept` |
| `backstage/templates/*.yaml` | Catalog template locations | Self-service templates for apps, infrastructure, releases, and deployments |

Register template locations in the Backstage app configuration:

```yaml
catalog:
  locations:
    - type: file
      target: ../../backstage/catalog-info.yaml
      rules:
        - allow: [Component, System, Domain, Resource, Template]
    - type: file
      target: ../../backstage/templates/new-web-application.yaml
      rules:
        - allow: [Template]
    - type: file
      target: ../../backstage/templates/new-postgresql-database.yaml
      rules:
        - allow: [Template]
    - type: file
      target: ../../backstage/templates/new-release.yaml
      rules:
        - allow: [Template]
```

Register additional template YAML files from `backstage/templates/` as needed.

### Install Backstage Plugins

Use [../integrations/BACKSTAGE_PLUGIN_GUIDE.md](../integrations/BACKSTAGE_PLUGIN_GUIDE.md) for plugin-specific setup:

- Kubernetes plugin for workload visibility.
- TeraSky Kubernetes Ingestor for catalog discovery from Kubernetes resources.
- Crossplane resources plugin for XR/managed-resource graph visibility.
- Argo CD plugin for sync and health status.
- Keycloak authentication and RBAC.
- TechDocs and observability plugins.

### Deploy Backstage With The Framework Template

For platform-owned Backstage instances, model Backstage itself with the framework template instead of keeping it as an external snowflake.

```kcl
import framework.templates.backstage.v1_0_0.backstage as bs
import framework.templates.postgresql.v1_0_0.postgresql as pg

_pg_spec = pg.CNPGClusterSpec {
    name = "backstage-db"
    namespace = "backstage"
    instances = 2
    storageSize = "10Gi"
}

_bs_spec = bs.BackstageHelmSpec {
    name = "backstage"
    namespace = "backstage"
    host = "backstage.example.com"
    postgresHost = "backstage-db-rw.backstage.svc"
    postgresSecretName = "backstage-db-app"
    cpuRequest = "500m"
    memoryRequest = "1Gi"
}
```

Required cluster services:

- The platform API gateway (`XGateway`, see "Platform API Gateway" below); set `host` on `BackstageHelmSpec` and render `build_backstage_routes` for its HTTPRoute.
- CloudNativePG operator for the PostgreSQL backing database.
- cert-manager for TLS, when exposed publicly.
- Keycloak, when using the documented auth path.

Render and deploy through the same GitOps path as any other platform component:

```bash
koncept validate --factory <backstage-factory>
koncept render helmfile --factory <backstage-factory> --output output
koncept policy check --factory <backstage-factory>
```

Review the output before applying it to a cluster.

## 6. Install Crossplane Platform APIs

Crossplane is optional and belongs to platform engineering, not ordinary application developers. Use it for curated infrastructure APIs such as databases, queues, object storage, identity, certificates, storage, and secrets.

High-level sequence:

1. Install Crossplane in the target cluster using the organization's approved method.
2. Review and apply pinned providers from `crossplane_v2/providers/`.
3. Review and apply pinned functions from `crossplane_v2/functions/`.
4. Review and apply selected APIs from `crossplane_v2/managed_resources/<service>/`.
5. Validate with `koncept crossplane test` and the runbooks in [../testing/CROSSPLANE_TESTING_GUIDE.md](../testing/CROSSPLANE_TESTING_GUIDE.md) and [../operations/E2_OPERATING_RUNBOOK.md](../operations/E2_OPERATING_RUNBOOK.md).

Example review commands:

```bash
find crossplane_v2/providers crossplane_v2/functions -type f -name '*.yaml' | sort
find crossplane_v2/managed_resources/postgres -type f -name '*.yaml' | sort
```

Apply only after review:

```bash
kubectl apply -f crossplane_v2/providers/kubernetes_provider/provider_kubernetes_install.yaml
kubectl apply -f crossplane_v2/providers/helm_provider/provider_kubernetes_install.yaml
kubectl apply -f crossplane_v2/functions/
kubectl apply -f crossplane_v2/managed_resources/postgres/
```

### Platform API Gateway (Gateway API, replaces Ingress)

The framework exposes HTTP services only through Gateway API `HTTPRoute`s (`route` on `WebAppModule`, `builders.route`, `gateway_api.HTTPRouteModule`); it never generates Ingress (ingress-nginx is retired upstream). The shared gateway is Envoy Gateway, provisioned by the `XGateway` API from `projects/platform`:

```bash
kubectl apply -f crossplane_v2/functions/function_kcl.yaml -f crossplane_v2/functions/function_auto_ready.yaml
kubectl apply -f crossplane_v2/managed_resources/gateway_api/xrd_gateway_api.yaml -f crossplane_v2/managed_resources/gateway_api/x_gateway_api.yaml
kubectl apply -f delivery/argocd/projects/platform-project.yaml -f delivery/argocd/applications/platform-dev-application.yaml
```

`XGateway` installs the pinned Envoy Gateway chart (with the Gateway API CRDs), then a GatewayClass, EnvoyProxy, the `gateway-system/platform-gateway` Gateway with `http` and `https` listeners, a cert-manager certificate for `tls.hostnames` and an HTTP→HTTPS redirect. Routes attach with `sectionName: https` for TLS hostnames and `sectionName: http` otherwise.

Local clusters: set `addresses` to the node IP (minikube: `minikube ip`) so the proxy Service gets it as an external IP on ports 80/443, and `tls.selfSignedCA: true` for a local CA. Disable any other controller binding those ports (for example `minikube addons disable ingress`). To trust the local CA in a browser, export it with `kubectl -n cert-manager get secret platform-gateway-local-ca -o jsonpath='{.data.ca\.crt}' | base64 -d > platform-ca.crt`.

Argo CD is served at `https://<platform host>/argocd`: apply `delivery/argocd/config/argocd-cmd-params-cm.yaml` and `delivery/argocd/config/argocd-cm.yaml` (see below) and restart `argocd-server`.

### GitOps For Curated XRs (Argo CD)

`koncept render crossplane` writes typed XRs for curated services to `output/crossplane/managed_resources/`. Commit that directory and let Argo CD sync it; Crossplane reconciles each XR through the matching `crossplane_v2/managed_resources/<service>/` API. `projects/erp` is the reference (Valkey cache, a single-instance CloudNativePG PostgreSQL and a single-instance Keycloak):

```bash
kubectl -n argocd patch configmap argocd-cm --type merge --patch-file delivery/argocd/config/argocd-cm.yaml
kubectl -n argocd patch configmap argocd-cmd-params-cm --type merge --patch-file delivery/argocd/config/argocd-cmd-params-cm.yaml
kubectl -n argocd rollout restart deployment argocd-server
kubectl apply -f delivery/argocd/projects/erp-project.yaml -f delivery/argocd/applications/erp-dev-application.yaml
```

### OpenBao (local development only)

The local platform stack renders the existing `openbao-smoke` XOpenBaoInstance for Argo CD.
It uses the `local-path` StorageClass, one Raft replica, OpenBao 2.7.3 and chart 0.30.8.
The composition generates the static seal Secret once, initializes OpenBao and configures the
`pii-kek` Transit key and the ERP backend Kubernetes auth role. Do not delete the seal Secret or
data PVC: losing the seal key makes the stored data unrecoverable.

This is **not production-ready**: the listener is HTTP, the seal key is stored alongside the
data in Kubernetes, there is no backup, and the single replica is not highly available. The
self-initialization does not retain a root token or recovery keys. A production deployment
needs a separately designed trusted TLS certificate, external KMS/HSM seal, backup and recovery
process, and multi-node HA. Do not store production secrets in this local instance.
The current XRD accepts only `local` and `development` environments.

After reviewing the API and composition, apply them and render the platform output:

```bash
kubectl apply -f crossplane_v2/managed_resources/openbao/xrd_openbao.yaml \
  -f crossplane_v2/managed_resources/openbao/x_openbao.yaml
koncept render crossplane --factory projects/platform/pre_releases/manifests/dev/factory \
  --output projects/platform/pre_releases/manifests/dev/output
```

Commit and publish the rendered XR for the `platform-dev` Argo CD application to adopt it;
local uncommitted output alone is not synced. For immediate local testing, after review apply
the rendered `managed_resources/xopenbaoinstance-openbao-smoke.yaml` directly. Verify with:

```bash
kubectl wait --for=condition=Ready xopenbaoinstance/openbao-smoke --timeout=300s
kubectl -n openbao-smoke wait --for=condition=Ready pod/openbao-smoke-0 --timeout=300s
kubectl -n openbao-smoke exec openbao-smoke-0 -- bao status
```

The chart's StatefulSet uses `OnDelete`: after a chart or image upgrade, a deliberate pod
restart is required to activate the new image. This interrupts the single local replica.
If the seal bootstrap Job has failed, inspect the Job and pod events first; after fixing its
cause, delete **only that Job** to allow Crossplane to recreate it. Never delete the seal
Secret or PVC as a retry shortcut.

Composition and pinned-chart regression test (requires Docker, Crossplane CLI, Helm and KCL
dependencies):

```bash
cd cmd/koncept
OPENBAO_COMPOSITION_TEST=1 go test ./internal/crossplane -run '^TestOpenBaoComposition$' -count=1
```

With the `crossplane-v2` minikube context active and `erp-backend-sa` present, run the
opt-in runtime test to check initialization, the image version, Kubernetes authentication,
and Transit datakey/decrypt without printing tokens or key material:

```bash
OPENBAO_RUNTIME_TEST=1 go test ./internal/crossplane -run '^TestOpenBaoLocalRuntime$' -count=1
```

### APISIX API Gateway (Crossplane XAPIGateway)

`projects/erp` renders an `XAPIGateway` (Apache APISIX 3.19.0, chart `apisix/apisix` 2.18.0, bundled etcd, Admin UI and the Apache `apisix-ingress-controller`). Envoy Gateway stays the edge and forwards `/api` and the Admin UI (`/apisix` → `/ui/`) to APISIX; read [API_GATEWAY_VS_GATEWAY_API.md](API_GATEWAY_VS_GATEWAY_API.md) first. Local etcd uses the `local-path` StorageClass (no Ceph/Longhorn needed on minikube).

```bash
kubectl apply -f crossplane_v2/managed_resources/apisix/xrd_apisix.yaml -f crossplane_v2/managed_resources/apisix/x_apisix.yaml
kubectl apply -f delivery/argocd/projects/erp-project.yaml -f delivery/argocd/projects/erp-apps-project.yaml
# Admin API keys, never committed (the namespace is also created by the composition)
kubectl create namespace apisix
kubectl -n apisix create secret generic apisix-admin-keys \
  --from-literal=admin="$(openssl rand -hex 16)" --from-literal=viewer="$(openssl rand -hex 16)"
# commit the rendered output; Argo CD syncs the XR (erp-dev) and the ApisixRoute (erp-apps-dev)
```

Open `https://bluesolution.es/apisix` and log in with the `admin` key: `kubectl -n apisix get secret apisix-admin-keys -o jsonpath='{.data.admin}' | base64 -d`.

### Nexus Repository (Argo CD, plain YAML)

`projects/nexus` renders plain Kubernetes YAML (no Crossplane) with `koncept render argocd`; Argo CD syncs it from Git. Nexus runs in namespace `nexus` with a PVC (`/nexus-data`, 50Gi, storage class from the site config) so uploaded artifacts survive restarts, and is served at `https://bluesolution.es/nexus` through the platform gateway.

```bash
koncept render argocd --factory projects/nexus/pre_releases/manifests/dev/factory \
  --output projects/nexus/pre_releases/manifests/dev/output/argocd
# commit the output, then:
kubectl apply -f delivery/argocd/projects/nexus-project.yaml -f delivery/argocd/applications/nexus-dev-application.yaml
# first login: user admin, password from the data volume
kubectl -n nexus exec deploy/nexus -- cat /nexus-data/admin.password
```

First start takes a few minutes (startup probe allows ~10 min). Change the admin password in the UI on first login.

### erp application workloads (Argo CD, plain YAML)

Application workloads of `projects/erp` (today the ERP API, [erp-backend](https://github.com/Javier-Godon/erp-backend)) are **not** Crossplane XRs: they live in a second pre-release, `projects/erp/pre_releases/manifests/dev_apps`, whose stack (`stacks/erp_apps_stack.k`) contains only components. It renders plain YAML with `koncept render argocd` and is synced by the `erp-apps-dev` Application (AppProject `erp-apps`, namespace `erp-backend`). The API is served through APISIX at `https://<platform host>/api` (an `ApisixRoute` rewrites it to the application context path `/shopping`; Swagger UI: `/api/swagger-ui/index.html`; see [API_GATEWAY_VS_GATEWAY_API.md](API_GATEWAY_VS_GATEWAY_API.md)) and uses the erp PostgreSQL (`erp-postgres-rw`) and Keycloak (`erp-keycloak-service`, issuer `https://<platform host>/iam/realms/railway`).

Create the Secrets out of band (the image is private on GHCR; credentials never live in Git):

```bash
kubectl create namespace erp-backend
# 1. image pull secret: classic GitHub PAT with read:packages
kubectl -n erp-backend create secret docker-registry ghcr-secret \
  --docker-server=ghcr.io --docker-username=<github user> --docker-password='<PAT>'
# 2. database: on the dev site the ERP schemas are owned by the superuser (they are also created by local
#    runs through NodePort 31543 with user `postgres`), so the API uses the same role there
kubectl -n erp-backend create secret generic erp-backend-db \
  --from-literal=username="$(kubectl -n erp-postgres get secret erp-postgres-superuser -o jsonpath='{.data.username}' | base64 -d)" \
  --from-literal=password="$(kubectl -n erp-postgres get secret erp-postgres-superuser -o jsonpath='{.data.password}' | base64 -d)"
# 3. Keycloak confidential clients of realm `railway` (admin-cli service account, iam-client); optional for start-up
kubectl -n erp-backend create secret generic erp-backend-keycloak \
  --from-literal=admin-client-secret='<admin-cli secret>' --from-literal=iam-client-secret='<iam-client secret>'
```

The stack also deploys the two admin UIs (Nuxt SPA + Nitro BFF, module `modules/appops/erp_admin_ui`) on the
same host: the **owner console** ([erp-owner-admin-interface](https://github.com/Javier-Godon/erp-owner-admin-interface))
at `/owner/` and the **tenant administration** ([erp-tenant-admin-interface](https://github.com/Javier-Godon/erp-tenant-admin-interface))
at `/admin/` (Gateway API `HTTPRoute`s on the platform gateway). Each BFF signs users in with its own confidential
Keycloak client (`erp-owner-admin-bff`, `erp-tenant-admin-bff`; redirect URI `https://<platform host>/<path>/auth/callback`,
post-logout `https://<platform host>/<path>/`, back-channel logout to the in-cluster Service
`http://erp-<owner|tenant>-admin.erp-backend.svc.cluster.local:3000/<path>/auth/backchannel-logout`), stores tokens in
Valkey (`erp-cache.erp-data`) and calls the API Service directly. Secrets and the gateway CA (self-signed on the dev
site, trusted by Node.js through `NODE_EXTRA_CA_CERTS`):

```bash
for ui in owner tenant; do
  kubectl -n erp-backend create secret generic erp-$ui-admin \
    --from-literal=oidc-client-secret='<secret of client erp-'$ui'-admin-bff>' \
    --from-literal=app-secret="$(openssl rand -base64 48)"
done
kubectl -n erp-backend create configmap platform-ca \
  --from-literal=ca.crt="$(kubectl -n gateway-system get secret platform-gateway-tls -o jsonpath='{.data.ca\.crt}' | base64 -d)"
```

**Image delivery.** Each application repository publishes its image from CD: after CI is green on `main`, its
Dagger pipeline (`dagger_go/`, GitHub-hosted `ubuntu-24.04` runner) re-runs the checks and e2e, builds the
`Dockerfile` and pushes `ghcr.io/javier-godon/<repo>:v0.1.0-<sha7>-<yyyyMMdd-HHmm UTC>` and `latest` with the
repository's `GITHUB_TOKEN`. The packages are private; the cluster pulls them with the docker-registry Secret
`ghcr-secret` in `erp-backend` (`erpBackendPullSecret`, used by the backend and both admin UIs). Deploying is a
GitOps step: pin the tag printed by the CD run (job summary / log) in `erpBackendVersion`, `erpOwnerAdminVersion`
or `erpTenantAdminVersion`, render, commit and push; Argo CD syncs it.

One-time GitHub setting per package: a package first pushed by hand (not by its repository's workflow) does not
let that workflow write to it, and CD fails with `403 Forbidden` on the blob upload. Open the package on GitHub
(Packages → `<package>` → Package settings → Manage Actions access), add the repository and give it the
**Write** role. `erp-owner-admin-interface`, `erp-tenant-admin-interface` and `erp-keycloak` need it.

Without CD (offline), the same image can be built and loaded by hand:

```bash
docker build -t ghcr.io/javier-godon/erp-owner-admin-interface:<version> ../erp-owner-admin-interface
minikube -p crossplane-v2 image load ghcr.io/javier-godon/erp-owner-admin-interface:<version>
```

Render, commit and register:

```bash
koncept render argocd --factory projects/erp/pre_releases/manifests/dev_apps/factory \
  --output projects/erp/pre_releases/manifests/dev_apps/output/argocd
# commit the output, then:
kubectl apply -f delivery/argocd/projects/erp-apps-project.yaml -f delivery/argocd/applications/erp-apps-dev-application.yaml
```

To deploy a new image, set `erpBackendVersion` in `projects/erp/stacks/development/profile_configurations.k` to the tag published by the erp-backend CD workflow (`v0.1.0-<sha7>-<timestamp>`), re-render and commit. The first start runs every Flyway migration (startup probe allows ~5 min).

PostgreSQL needs the CloudNativePG operator and, for superuser access, a Secret created out of band (credentials never live in Git):

```bash
helm repo add cnpg https://cloudnative-pg.github.io/charts
helm install cnpg cnpg/cloudnative-pg --version 0.29.1 -n cnpg-system --create-namespace
kubectl apply -f crossplane_v2/managed_resources/postgres/xrd_postgres.yaml -f crossplane_v2/managed_resources/postgres/x_postgres.yaml
kubectl create namespace erp-postgres
kubectl -n erp-postgres create secret generic erp-postgres-superuser --type=kubernetes.io/basic-auth \
  --from-literal=username=postgres --from-literal=password='<password>'
```

On the dev site the primary is exposed on NodePort 31543 (`postgresNodePort`), so `jdbc:postgresql://<node ip>:31543/blue_postgres` reaches it with user `postgres` and the Secret's password; the application role's generated credentials are in Secret `erp-postgres-app`.

Keycloak (`XKeycloak`, served at `https://<platform host>/iam` through the gateway) needs the Keycloak operator, which watches only the namespace it runs in, so the XR targets the operator namespace (`keycloak`). The database Secret is created out of band in that namespace; Keycloak keeps its realms, users and clients in the PostgreSQL database and schema named by the XR (`blue_postgres`, schema `keycloak`):

```bash
kubectl apply -f crossplane_v2/managed_resources/keycloak/crd/ -f crossplane_v2/managed_resources/keycloak/kubernetes/
kubectl apply -f crossplane_v2/managed_resources/keycloak/crossplane/xrd_keycloak.yaml -f crossplane_v2/managed_resources/keycloak/crossplane/x_keycloak.yaml
kubectl -n keycloak create secret generic keycloak-db-secret \
  --from-literal=username=postgres --from-literal=password='<password>'
```

When Keycloak moves under a path (`route.path: /iam`), every realm that sets a `frontendUrl` must use the same public URL (`https://<platform host>/iam`); otherwise issuer, login and redirect URLs point at the old address. Relying parties must use the issuer `https://<platform host>/iam/realms/<realm>`.

**Login theme (`erp`).** The login pages of realm `railway` use the Keycloakify theme `erp` from [erp-keycloak-theme](https://github.com/Javier-Godon/erp-keycloak-theme) (Nuxt UI look; brand chosen by OIDC client: owner console violet "Plataforma ERP", tenant administration blue "ERP Admin"). It ships the operator-recommended way, as a custom Keycloak image with the theme JAR in `/opt/keycloak/providers`:

1. In erp-keycloak-theme, `pnpm image:load` builds the JAR and `ghcr.io/javier-godon/erp-keycloak:26.4.0-erp-theme-<version>-<sha7>` (`FROM quay.io/keycloak/keycloak:26.4.0`) and loads it into minikube (`minikube -p crossplane-v2 image load`); nothing is pushed.
2. Pin it in `keycloakImage` (`projects/erp/stacks/development/profile_configurations.k`) and render (`cd projects/erp/pre_releases/manifests/dev && koncept render crossplane`): the `XKeycloak` gets `spec.image` and `spec.startOptimized: false`, which the composition copies to the Keycloak CR. The image is not pre-built with `kc.sh build`, so Keycloak runs its build step at start-up and build-time options (database, `http-relative-path`, health) stay in the CR; without `startOptimized: false` the operator would start the custom image with `--optimized`.
3. The operator pulls Keycloak images with `Always` by default, which fails for images that only exist in the cluster; `keycloak_operator_deployment.yaml` sets `KC_OPERATOR_KEYCLOAK_IMAGE_PULL_POLICY=IfNotPresent` (tags are immutable). Apply it with `kubectl -n keycloak apply -f crossplane_v2/managed_resources/keycloak/kubernetes/keycloak_operator_deployment.yaml`. If a Keycloak pod is already stuck in `ImagePullBackOff`, delete it once: the StatefulSet does not replace a pod that never became ready.
4. Realm settings (admin console → Realm settings, or the admin REST API): login theme `erp`; internationalization enabled with `es` (default) and `en`, so the theme shows Spanish by default with a language switcher.

**Operator security (realm `railway`).** `scripts/erp_keycloak_operator_security.py` applies, idempotently and through the admin REST API (Python standard library only; credentials only from the environment):

```bash
export KEYCLOAK_URL=https://<platform host>/iam KEYCLOAK_INSECURE_TLS=1   # self-signed dev certificate
export KEYCLOAK_ADMIN_USERNAME=<master admin> KEYCLOAK_ADMIN_PASSWORD=<password>
python3 scripts/erp_keycloak_operator_security.py --operator-mfa \
  --private-key-jwt erp-owner-admin-bff=http://erp-owner-admin.erp-backend.svc.cluster.local:3000/owner/auth/jwks.json \
  --private-key-jwt erp-tenant-admin-bff=http://erp-tenant-admin.erp-backend.svc.cluster.local:3000/admin/auth/jwks.json
```

- `--operator-mfa`: browser flow `browser-operator-mfa` (copy of `browser`; becomes the realm's browser flow). Users with the realm role `platform_admin` must pass the OTP Form after the password (no OTP yet → *Configure OTP*); the optional 2FA of everybody else is unchanged. The executions emit `amr` (`pwd`, `otp`, max age 10 h, the SSO maximum: without a max age Keycloak drops `otp` from tokens issued later, including every refresh) and an `amr` mapper on the owner console clients puts it in their tokens. The owner console's BFF refuses operator tokens without a second factor.
- `--private-key-jwt CLIENT_ID=JWKS_URL`: the client authenticates with *Signed JWT* (ES256) using the keys the BFF publishes at `<basePath>/auth/jwks.json` (in-cluster Service URL, like back-channel logout). Deploy the UI with `oidc-client-private-key` in its secret **before** switching the client; the secret then stops working for that client. Key rotation: replace the secret key and restart the UI (the new key has a new `kid`; Keycloak refetches the JWKS).

```bash
kubectl -n erp-backend patch secret erp-owner-admin --type merge -p \
  "{\"data\":{\"oidc-client-private-key\":\"$(openssl ecparam -name prime256v1 -genkey -noout | openssl pkcs8 -topk8 -nocrypt | base64 -w0)\"}}"
```

Both UIs use it (the tenant administration from image `v0.1.0-8a1011e` on). A BFF whose secret carries `oidc-client-private-key` always signs a client assertion: if its Keycloak client still expects the secret, every login ends in `/auth/error` and the BFF logs `unauthorized_client`. Switch the client in the same change that deploys such an image.

Valkey Admin (`adminUi` on `XValkeyInstance`, served at `https://<platform host>/valkey-admin/`) is published through the gateway and has no login of its own, so the route is protected by an Envoy Gateway basic-auth `SecurityPolicy`. Create the Secret out of band in the cache namespace before the XR syncs (until it exists the gateway rejects requests, it never serves the UI unauthenticated):

```bash
kubectl create namespace erp-data
kubectl -n erp-data create secret generic valkey-admin-basic-auth \
  --from-file=.htpasswd=<(htpasswd -nbs admin '<password>')
```

`/valkey-admin` redirects to `/valkey-admin/` (the UI loads assets with relative URLs); the route strips the prefix before forwarding, and the UI derives its WebSocket URL from the page path, so the same route carries it. The UI is preconfigured with the Valkey Service of the XR.

The `argocd-cm` patch sets the public URL, annotation resource tracking and a health check for `koncept.bluesolution.es` XRs; `argocd-cmd-params-cm` serves Argo CD under `/argocd` behind the gateway. The `erp` AppProject only allows the XR kinds the project renders.

If an XR is deleted and Argo CD self-heals it immediately, the new XR can see its namespace while it is still terminating. It then converges on the next provider-kubernetes poll (default 10 minutes).

The curated hand-authored `crossplane_v2/` APIs are separate from generated `koncept render crossplane` output. Do not turn every application workload into a Crossplane API. Follow [../integrations/CROSSPLANE_PATTERNS.md](../integrations/CROSSPLANE_PATTERNS.md).

## 7. Production Readiness Checklist

- `koncept` binary or container image is pinned and verified.
- KCL version is pinned for CI and local development.
- Default render path is chosen and documented for the team.
- CI runs `koncept validate`, `koncept policy check`, and golden checks for supported outputs.
- Backstage backend runtime has `koncept` on `PATH` before enabling scaffolder actions.
- Backstage templates are registered from version-controlled files.
- Secrets are supplied by environment variables or secret managers, not by committed YAML.
- Crossplane providers, functions, and managed-resource APIs are reviewed before apply.
- Runtime acceptance tests are scheduled or manually runnable for real cluster dependencies.

## Related Docs

- [../developer/README.md](../developer/README.md) for developer-facing workflows.
- [../operations/README.md](../operations/README.md) for CLI distribution, security, publishing, and governance.
- [../integrations/BACKSTAGE_PLUGIN_GUIDE.md](../integrations/BACKSTAGE_PLUGIN_GUIDE.md) for Backstage plugin details.
- [../integrations/CROSSPLANE_PATTERNS.md](../integrations/CROSSPLANE_PATTERNS.md) for Crossplane architecture and patterns.
- [../testing/README.md](../testing/README.md) for verification and acceptance testing.
