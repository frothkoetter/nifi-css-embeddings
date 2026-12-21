#!/usr/bin/env bash
# Local NiFi processor tests. Does not call Azure or CSS and needs no API keys.
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi

.venv/bin/python -m pip install --disable-pip-version-check -r PutCssVector/requirements.txt pytest

set +e
.venv/bin/python -m pytest tests/test_nifi_load.py tests/test_put_css_vector.py
pytest_rc=$?
version=$(.venv/bin/python - << 'PY'
import tests.test_nifi_load as load

load._install_nifi_stub()
module, _descriptor = load._exec_like_nifi(None)
print(module.PutCssVector.ProcessorDetails.version)
PY
)
version_rc=$?
set -e

if [[ "$pytest_rc" -eq 0 && "$version_rc" -eq 0 ]]; then
  echo pass
else
  echo fail
fi
if [[ "$version_rc" -eq 0 ]]; then
  echo "version=${version}"
else
  echo "version="
fi

if [[ "$pytest_rc" -ne 0 ]]; then
  exit "$pytest_rc"
fi
exit "$version_rc"
