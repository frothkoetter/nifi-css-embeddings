#!/usr/bin/env bash
# GET the Knox token OpenSearch root and index list. CSS_TOKEN stays in the environment.
set -euo pipefail

if [[ -z "${CSS_TOKEN:-}" ]]; then
  echo "error: CSS_TOKEN is empty"
  exit 1
fi

CSS_URL="${CSS_URL:-https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/}"
css_base="${CSS_URL%/}/"
failed=0

fetch_url() {
  local url="$1"
  local bodyfile http rc
  bodyfile=$(mktemp)
  set +e
  http=$(curl -sS --max-time 20 -o "$bodyfile" -w '%{http_code}' \
    -H "Authorization: Bearer ${CSS_TOKEN}" \
    "${url}" 2>"${bodyfile}.err")
  rc=$?
  set -e
  if [[ "$rc" -ne 0 || -z "$http" ]]; then
    http="000"
  fi
  CSS_HTTP="$http" CSS_BODY_FILE="$bodyfile" python3 - << 'PY'
import os
from pathlib import Path

token = os.environ.get("CSS_TOKEN", "")
status = os.environ.get("CSS_HTTP", "")
body_path = Path(os.environ["CSS_BODY_FILE"])
text = body_path.read_text(encoding="utf-8", errors="replace")
err = Path(str(body_path) + ".err").read_text(encoding="utf-8", errors="replace")
if err and not text:
    text = err
if token:
    text = text.replace(token, "[REDACTED]")
print(f"http_status={status}")
print("body=" + text[:500])
if status == "401":
    print("the token was rejected")
PY
  rm -f "$bodyfile" "${bodyfile}.err"
  if [[ "$http" != "200" ]]; then
    failed=1
  fi
}

fetch_url "${css_base}"
fetch_url "${css_base}_cat/indices?v"
exit "$failed"
