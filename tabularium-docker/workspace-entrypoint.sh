#!/usr/bin/env bash
set -euo pipefail

export HERMES_HOME="${HERMES_HOME:-/home/hermes/.hermes}"
export SWARM_YAML="${SWARM_YAML:-/app/swarm.yaml}"

if [[ -x /app/scripts/workspace-swarm-bootstrap.sh ]]; then
  /app/scripts/workspace-swarm-bootstrap.sh
fi

exec node /app/server-entry.js
