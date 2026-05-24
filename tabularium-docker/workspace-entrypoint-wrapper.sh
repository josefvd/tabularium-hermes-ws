#!/usr/bin/env bash
# Fix mounted ~/.hermes volume ownership, then drop to hermes user.
set -euo pipefail

if [[ "$(id -u)" -eq 0 ]]; then
  mkdir -p /home/hermes/.hermes /app/.runtime
  chown -R hermes:hermes /home/hermes/.hermes /home/hermes/.local /app/.runtime 2>/dev/null || true
  exec gosu hermes /app/scripts/workspace-entrypoint.sh "$@"
fi

exec /app/scripts/workspace-entrypoint.sh "$@"
