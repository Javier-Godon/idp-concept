#!/usr/bin/env bash
# Forward the in-cluster dev services to localhost so a locally running app (e.g. Nuxt `npm run dev`) can use them.
# Services stay ClusterIP-only; nothing is exposed on the node. Stop with Ctrl+C.
#
#   valkey    -> redis://127.0.0.1:6379      (erp-data/erp-cache, no password in dev)
#   postgres  -> postgresql://127.0.0.1:5432 (erp-postgres/erp-postgres-rw)
set -euo pipefail

command -v kubectl >/dev/null || { echo "kubectl is required" >&2; exit 1; }

pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT INT TERM

forward() {
  local namespace=$1 service=$2 local_port=$3 remote_port=$4
  kubectl -n "$namespace" port-forward "svc/$service" "${local_port}:${remote_port}" >/dev/null &
  pids+=("$!")
  echo "forwarding 127.0.0.1:${local_port} -> ${namespace}/${service}:${remote_port}"
}

targets=("${@:-valkey}")
for target in "${targets[@]}"; do
  case "$target" in
    valkey) forward erp-data erp-cache 6379 6379 ;;
    postgres) forward erp-postgres erp-postgres-rw 5432 5432 ;;
    *) echo "unknown target '$target' (valkey|postgres)" >&2; exit 1 ;;
  esac
done

wait
