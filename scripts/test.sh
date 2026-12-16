#!/bin/bash
# Run the complete hardware-free suite; missing dependencies must not look green.
set -euo pipefail
PROJECT_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$PROJECT_ROOT"

[[ $(uname -s) == Linux ]] || {
    echo "Run these tests in Linux or WSL; see doc/DEVELOPMENT.md." >&2
    exit 1
}
for tool in rsync ssh; do
    command -v "$tool" >/dev/null || {
        echo "Install $tool before running tests; see doc/DEVELOPMENT.md." >&2
        exit 1
    }
done
PYTHON=${JUKEBOX_TEST_PYTHON:-"$PROJECT_ROOT/.venv-web/bin/python"}
[[ -x $PYTHON ]] || {
    echo "Create .venv-web and install requirements_web.txt; see doc/DEVELOPMENT.md." >&2
    exit 1
}
"$PYTHON" -c 'import flask, waitress, mutagen'
"$PYTHON" -m compileall -q src scripts tests
for script in scripts/*.sh; do bash -n "$script"; done
"$PYTHON" -W error::ResourceWarning - <<'PY'
import sys
import unittest

suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.testsRun:
    print("No tests discovered.", file=sys.stderr)
if result.skipped:
    print("Incomplete validation: skipped tests are not accepted.", file=sys.stderr)
sys.exit(0 if result.wasSuccessful() and result.testsRun and not result.skipped else 1)
PY
