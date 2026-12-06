"""
Shared platform stack: API gateway + routes for platform tools.
Profile-specific folders override only the values that differ.
"""

import framework.models.stack
import framework.models.compatibility as compat
import framework.templates.openbao.v1_0_0.openbao as openbao
import platform.modules.networking.platform_gateway.platform_gateway_module_def as gateway
import platform.modules.networking.service_routes.service_routes_module_def as routes
# koncept:imports:end

schema PlatformStack(stack.Stack):
    compatibility = compat.FrameworkCompatibility {
        version = "dev"
        versionConstraint = ">=0.1.0 <1.0.0"
        supportTier = "tier-1"
        source = "local"
        supportWindow = "until next minor framework release"
    }

    # The XGateway composition owns the gateway namespace; route namespaces belong to their tools.
    k8snamespaces = []

    _gateway = gateway.PlatformGatewayModule {
        name = "platform-gateway"
        namespace = "gateway-system"
        asset = {version = "v1.9.2"}
        configurations = instanceConfigurations
        dependsOn = []
    }.instance

    _argocd_route = routes.ArgoCDRouteModule {
        name = "argocd"
        namespace = "argocd"
        asset = {version = "v3.5.4"}
        configurations = instanceConfigurations
        dependsOn = []
    }.instance

    # Local-only until a production seal, TLS, and backup strategy are available.
    _openbao = openbao.OpenBaoModule {
        name = "openbao-smoke"
        namespace = "openbao-smoke"
        component = "openbao"
        asset = {version = "0.30.8"}
        configurations = instanceConfigurations
        dependsOn = []
        openbaoName = "openbao-smoke"
        chartVersion = "0.30.8"
        mode = "standalone"
        replicas = 1
        storageSize = "1Gi"
        storageClassName = "local-path"
        tlsDisable = True
        crossplaneSpec = {
            releaseName = "openbao-smoke"
            chartVersion = "0.30.8"
            imageTag = "2.7.3"
            replicas = 1
            storageSize = "1Gi"
            storageClass = "local-path"
            seal = {secretName = "openbao-static-seal", keyId = "static-1"}
            transit = {mount = "transit", keys = [{name = "pii-kek", $type = "aes256-gcm96"}]}
            kubernetesAuth.roles = [{
                name = "erp-backend"
                serviceAccounts = ["erp-backend-sa"]
                namespaces = ["erp-backend"]
                tokenTtl = "1h"
                transit = [{key = "pii-kek", operations = ["datakey/plaintext", "decrypt"]}]
            }]
            environment = "local"
            owner = "platform-team"
        }
    }.instance

    # koncept:modules:end

    components = []  # koncept:components
    accessories = [_gateway, _argocd_route] + ([_openbao] if instanceConfigurations.footprint == "local" else [])  # koncept:accessories
