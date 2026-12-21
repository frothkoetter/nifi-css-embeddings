#!/usr/bin/env bash
# GET the Knox token OpenSearch root and index list. CSS_TOKEN stays in the environment.
set -euo pipefail

CSS_TOKEN=$(python3 - << 'PY'
import os
token = os.environ.get("CSS_TOKEN", "")
token = token.strip()
if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
    token = token[1:-1].strip()
if token.lower().startswith("bearer "):
    token = token[7:].strip()
print(token, end="")
PY
)
export CSS_TOKEN

if [[ -z "${CSS_TOKEN}" ]]; then
  echo "token_set=no"
  echo "token_len=0"
  echo "error: CSS_TOKEN is empty"
  exit 1
fi

echo "token_set=yes"
echo "token_len=${#CSS_TOKEN}"

TOKEN_CSS_URL="https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/"
if [[ -n "${CSS_URL:-}" && "${CSS_URL}" == *cdp-proxy-token* ]]; then
  css_base="${CSS_URL%/}/"
  url_source="CSS_URL"
else
  css_base="${TOKEN_CSS_URL}"
  url_source="default"
fi
safe_url="${css_base//${CSS_TOKEN}/[REDACTED]}"
echo "url_source=${url_source}"
echo "url=${safe_url}"
failed=0
auth_mode=""

print_result() {
  local url="$1"
  local mode="$2"
  local http="$3"
  local bodyfile="$4"
  local headerfile="$5"
  CSS_HTTP="$http" CSS_BODY_FILE="$bodyfile" CSS_HEADER_FILE="$headerfile" CSS_URL_PUBLIC="$url" CSS_AUTH_MODE="$mode" python3 - << 'PY'
import os
from pathlib import Path

token = os.environ.get("CSS_TOKEN", "")
status = os.environ.get("CSS_HTTP", "")
url = os.environ.get("CSS_URL_PUBLIC", "")
mode = os.environ.get("CSS_AUTH_MODE", "")
body = Path(os.environ["CSS_BODY_FILE"]).read_text(encoding="utf-8", errors="replace")
err = Path(os.environ["CSS_BODY_FILE"] + ".err").read_text(encoding="utf-8", errors="replace")
headers = Path(os.environ["CSS_HEADER_FILE"]).read_text(encoding="utf-8", errors="replace")
if err and not body:
    body = err
if token:
    body = body.replace(token, "[REDACTED]")
    headers = headers.replace(token, "[REDACTED]")
    url = url.replace(token, "[REDACTED]")
www = ""
for line in headers.splitlines():
    if line.lower().startswith("www-authenticate:"):
        www = line.split(":", 1)[1].strip()
if mode == "bearer":
    curl = f'curl -sS --max-time 20 -H "Authorization: Bearer [REDACTED]" "{url}"'
else:
    curl = f'curl -sS --max-time 20 -u "Token:[REDACTED]" "{url}"'
print(f"url={url}")
print(f"curl={curl}")
print(f"http_status={status}")
print(f"WWW-Authenticate={www}")
print("body=" + body[:500])
if status == "401":
    print("the token was rejected")
PY
}

LAST_HTTP=""

run_curl() {
  local url="$1"
  local mode="$2"
  local bodyfile headerfile http rc
  bodyfile=$(mktemp)
  headerfile=$(mktemp)
  set +e
  if [[ "$mode" == "bearer" ]]; then
    http=$(curl -sS --max-time 20 -D "$headerfile" -o "$bodyfile" -w '%{http_code}' \
      -H "Authorization: Bearer ${CSS_TOKEN}" \
      "${url}" 2>"${bodyfile}.err")
  else
    http=$(curl -sS --max-time 20 -D "$headerfile" -o "$bodyfile" -w '%{http_code}' \
      -u "Token:${CSS_TOKEN}" \
      "${url}" 2>"${bodyfile}.err")
  fi
  rc=$?
  set -e
  if [[ "$rc" -ne 0 || -z "$http" ]]; then
    http="000"
  fi
  print_result "$url" "$mode" "$http" "$bodyfile" "$headerfile"
  rm -f "$bodyfile" "${bodyfile}.err" "$headerfile"
  LAST_HTTP="$http"
}

fetch_url() {
  local url="$1"
  if [[ "$auth_mode" == "token-user" ]]; then
    run_curl "$url" "token-user"
  else
    run_curl "$url" "bearer"
    if [[ "$LAST_HTTP" == "401" ]]; then
      run_curl "$url" "token-user"
      if [[ "$LAST_HTTP" == "200" ]]; then
        auth_mode="token-user"
      fi
    elif [[ "$LAST_HTTP" == "200" ]]; then
      auth_mode="bearer"
    fi
  fi
  if [[ "$LAST_HTTP" != "200" ]]; then
    failed=1
  fi
}

fetch_url "${css_base}"
fetch_url "${css_base}_cat/indices?v"
exit "$failed"
