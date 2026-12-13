"""
erp project-specific configuration schema.
Extends BaseConfigurations with project-specific fields.
"""

import framework.models.configurations as base

schema ErpConfigurations(base.BaseConfigurations):
    cacheNamespace?: str
    valkeyAdminHostname?: str
    valkeyAdminPath?: str
    valkeyAdminBasicAuthSecret?: str
    postgresNamespace?: str
    postgresFootprint?: "local" | "development" | "staging" | "production"
    postgresDatabase?: str
    postgresSuperuserSecret?: str
    postgresNodePort?: int
    postgresClusterName?: str
    keycloakNamespace?: str
    keycloakFootprint?: "local" | "development" | "staging" | "production"
    keycloakHostname?: str
    keycloakPath?: str
    keycloakDbSchema?: str
    keycloakDbSecret?: str
    # Custom Keycloak image with the ERP login theme (erp-keycloak-theme), not pre-built (`kc.sh build`).
    keycloakImage?: str
    footprint?: "local" | "development" | "staging" | "production"
    # erp-backend (Spring Boot API, Tier-1 GitOps YAML via the dev_apps pre-release)
    erpBackendImage?: str
    erpBackendVersion?: str
    erpBackendPaymentsOutboxEnabled?: bool
    # Context path the application serves under, and the public prefix APISIX publishes it at.
    erpBackendPath?: str
    erpApiPath?: str
    erpBackendPullSecret?: str
    erpBackendDbSecret?: str
    erpBackendKeycloakSecret?: str
    erpBackendKeycloakRealm?: str
    # OpenBao Transit for PII envelope encryption (the backend refuses to start without a durable key provider):
    # in-cluster base URL, Kubernetes auth role bound to the backend service account, and the KEK name.
    erpBackendOpenBaoUrl?: str
    erpBackendOpenBaoRole?: str
    erpBackendOpenBaoTransitKey?: str = "pii-kek"
    # ERP admin UIs (Nuxt SPA + Nitro BFF), published under sub-paths of erpUiHostname.
    erpUiHostname?: str
    # ConfigMap (key `ca.crt`) with the CA of the gateway certificate, created out of band in appsNamespace.
    platformCaConfigMap?: str
    erpOwnerAdminImage?: str
    erpOwnerAdminVersion?: str
    erpOwnerAdminPath?: str
    erpOwnerAdminOidcClientId?: str
    erpOwnerAdminSecret?: str
    erpTenantAdminImage?: str
    erpTenantAdminVersion?: str
    erpTenantAdminPath?: str
    erpTenantAdminOidcClientId?: str
    erpTenantAdminSecret?: str
    # APISIX API gateway (curated XAPIGateway); the Admin API keys Secret is created out of band in apisixNamespace.
    apisixNamespace?: str
    apisixName?: str
    apisixFootprint?: "local" | "development" | "staging" | "production"
    apisixHostname?: str
    apisixAdminKeySecret?: str
    apisixAdminAllowCidrs?: [str]
    apisixEtcdStorageClass?: str
