#!/usr/bin/env bash
# Bootstrap Hermes swarm worker profiles inside the workspace container.
set -euo pipefail

HERMES_HOME="${HERMES_HOME:-/home/hermes/.hermes}"
PROFILES_DIR="${HERMES_HOME}/profiles"
SWARM_YAML="${SWARM_YAML:-/app/swarm.yaml}"
DEFAULT_MODEL="${HERMES_DEFAULT_MODEL:-zai-org-glm-4.7}"
PROVIDER="${HERMES_MODEL_PROVIDER:-custom}"
BASE_URL="${OPENAI_BASE_URL:-https://api.venice.ai/api/v1}"

mkdir -p "${PROFILES_DIR}" "${HERMES_HOME}"

if [[ ! -f "${HERMES_HOME}/config.yaml" ]]; then
  cat > "${HERMES_HOME}/config.yaml" <<EOF
model:
  provider: ${PROVIDER}
  base_url: ${BASE_URL}
  default: ${DEFAULT_MODEL}
  max_turns: 90
terminal:
  backend: local
  timeout: 180
context_compression:
  enabled: true
  threshold: 50
  target_ratio: 20
  protect_last: 20
EOF
fi

if [[ -n "${VENICE_API_KEY:-${HERMES_API_TOKEN:-}}" ]]; then
  cat > "${HERMES_HOME}/.env" <<EOF
OPENAI_API_KEY=${VENICE_API_KEY:-${HERMES_API_TOKEN}}
OPENAI_BASE_URL=${BASE_URL}
EOF
  chmod 600 "${HERMES_HOME}/.env" || true
fi

if [[ ! -f "${SWARM_YAML}" ]]; then
  echo "workspace-swarm-bootstrap: no ${SWARM_YAML} — skip profiles"
  exit 0
fi

python3 <<'PY'
import os
import yaml
from pathlib import Path

hermes_home = Path(os.environ["HERMES_HOME"])
profiles = hermes_home / "profiles"
swarm_yaml = Path(os.environ.get("SWARM_YAML", "/app/swarm.yaml"))
source_cfg = hermes_home / "config.yaml"
source_env = hermes_home / ".env"
provider = os.environ.get("HERMES_MODEL_PROVIDER", "custom")
base_url = os.environ.get("OPENAI_BASE_URL", "https://api.venice.ai/api/v1")
default_model = os.environ.get("HERMES_DEFAULT_MODEL", "zai-org-glm-4.7")

data = yaml.safe_load(swarm_yaml.read_text(encoding="utf-8")) or {}
workers = data.get("workers") or []
local_bin = Path.home() / ".local" / "bin"
local_bin.mkdir(parents=True, exist_ok=True)

hermes_bin = os.environ.get("HERMES_CLI_BIN", "hermes")

for w in workers:
    wid = w.get("id")
    if not wid:
        continue
    model = w.get("model") or default_model
    profile = profiles / wid
    profile.mkdir(parents=True, exist_ok=True)

    cfg_path = profile / "config.yaml"
    if source_cfg.exists():
        cfg = yaml.safe_load(source_cfg.read_text(encoding="utf-8")) or {}
    else:
        cfg = {}
    cfg.setdefault("model", {})
    if isinstance(cfg["model"], dict):
        cfg["model"]["provider"] = provider
        cfg["model"]["default"] = model
        cfg["model"]["base_url"] = base_url
    cfg_path.write_text(yaml.dump(cfg, sort_keys=False), encoding="utf-8")

    env_link = profile / ".env"
    if source_env.exists():
        if env_link.is_symlink() or env_link.exists():
            env_link.unlink(missing_ok=True)
        env_link.symlink_to(source_env)

    wrapper = local_bin / wid
    wrapper.write_text(
        f"""#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME={profile}
export OPENAI_BASE_URL={base_url}
exec {hermes_bin} chat --continue "$@"
""",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    print(f"  profile+wrapper: {wid} model={model}")

print(f"swarm bootstrap: {len(workers)} workers")
PY
