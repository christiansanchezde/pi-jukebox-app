#!/bin/bash
# Secrets remain local to the target directory and are not deployed.
set -euo pipefail
PROJECT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$PROJECT_ROOT"
[[ -f .web.env && ! -L .web.env ]] || {
    echo "Run .venv-web/bin/python scripts/configure_web.py first." >&2
    exit 1
}
[[ $(stat -c '%u' .web.env) == "$(id -u)" && $(stat -c '%a' .web.env) == 600 ]] || {
    echo ".web.env must be owned by this user with permissions 600." >&2
    exit 1
}
set -a
source .web.env
set +a
export PYTHONPATH="$PROJECT_ROOT/src"
exec "$PROJECT_ROOT/.venv-web/bin/python" -m webui.server
