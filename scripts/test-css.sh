#!/usr/bin/env bash
# GET the CSS root and index list. Secrets come from the environment only.
set -euo pipefail

CSS_URL="${CSS_URL:-https://triton-css-master0.se-sandb.a465-9q4k.cloudera.site:9200}"
CSS_URL="${CSS_URL%/}"

if [[ -z "${CSS_USER:-}" || -z "${CSS_PASSWORD:-}" ]]; then
  echo "error missing CSS_USER or CSS_PASSWORD"
  exit 1
fi

authfile=$(mktemp)
chmod 600 "$authfile"
cleanup() {
  rm -f "$authfile"
}
trap cleanup EXIT

python3 - "$authfile" << 'PY'
import os
import sys

user = os.environ["CSS_USER"]
password = os.environ["CSS_PASSWORD"]

def esc(value):
    return value.replace("\\", "\\\\").replace('"', '\\"')

path = sys.argv[1]
with open(path, "w", encoding="utf-8") as handle:
    handle.write(f'user = "{esc(user)}:{esc(password)}"\n')
PY

request() {
  local path="$1"
  local err rc code
  err=$(mktemp)
  set +e
  code=$(curl -vk --max-time 20 --silent --show-error --output /dev/null \
    --write-out '%{http_code}' --config "$authfile" "${CSS_URL}${path}" 2>"$err")
  rc=$?
  set -e
  if [[ -s "$err" ]]; then
    grep -v -F -e "Authorization:" -e "$CSS_PASSWORD" "$err" >&2 || true
  fi
  rm -f "$err"
  if [[ ! "$code" =~ ^[0-9]+$ ]]; then
    code=000
  fi
  printf '%s %s\n' "$rc" "$code"
}

finish_http() {
  local rc="$1"
  local code="$2"
  if [[ "$rc" -eq 28 ]]; then
    echo timeout
    exit 1
  fi
  if [[ "$code" == "401" ]]; then
    echo 401
    exit 1
  fi
  if [[ "$rc" -ne 0 || "$code" == "000" ]]; then
    echo "error curl=${rc} http=${code}"
    exit 1
  fi
  if [[ "$code" -lt 200 || "$code" -ge 300 ]]; then
    echo "error curl=${rc} http=${code}"
    exit 1
  fi
}

read -r root_rc root_code < <(request "/")
finish_http "$root_rc" "$root_code"
read -r cat_rc cat_code < <(request "/_cat/indices?v")
finish_http "$cat_rc" "$cat_code"
echo reachable+auth
