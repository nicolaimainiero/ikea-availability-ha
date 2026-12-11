#!/usr/bin/env bash
# Installs the test dependencies plus the home-assistant-frontend package in
# exactly the version the installed Home Assistant expects (the integration
# depends on "frontend", which needs it, but pytest-homeassistant-custom-component
# does not pull it in).
set -euo pipefail
PYTHON="${PYTHON:-python}"
"$PYTHON" -m pip install -r requirements_test.txt
FRONTEND_REQ=$("$PYTHON" - <<'PY'
import json, pathlib
import homeassistant.components.frontend as frontend
manifest = json.loads((pathlib.Path(frontend.__file__).parent / "manifest.json").read_text())
print(next(r for r in manifest["requirements"] if r.startswith("home-assistant-frontend")))
PY
)
echo "Installing $FRONTEND_REQ"
"$PYTHON" -m pip install "$FRONTEND_REQ"
