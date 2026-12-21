#!/usr/bin/env bash
# GET the CSS root and index list. Secrets come from the environment only.
# Port 9200 is VPC-only. The documented path is CSS_URL, the Knox gateway.
# If CSS_HOST is set and CSS_URL is not, this uses "https://${CSS_HOST}:9200/".
set -euo pipefail

DEFAULT_CSS_URL="https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-api/opensearch/"

if [[ -z "${USERNAME:-}" ]]; then
  echo "error: USERNAME is empty"
  exit 1
fi
if [[ -z "${PASSWORD:-}" ]]; then
  echo "error: PASSWORD is empty"
  exit 1
fi

if [[ -n "${CSS_HOST:-}" && -z "${CSS_URL:-}" ]]; then
  if [[ "${CSS_HOST}" == *":"* || "${CSS_HOST}" == *"/"* || "${CSS_HOST}" == *" "* ]]; then
    echo "error: CSS_HOST must be a hostname only, with no scheme or port"
    exit 1
  fi
  css_base="https://${CSS_HOST}:9200/"
else
  css_base="${CSS_URL:-${DEFAULT_CSS_URL}}"
  css_base="${css_base%/}/"
fi

request() {
  local url="$1"
  local err rc code
  err=$(mktemp)
  set +e
  code=$(curl -vk --max-time 20 --silent --show-error --output /dev/null \
    --write-out '%{http_code}' \
    -u "${USERNAME}:${PASSWORD}" \
    "${url}" \
    2>"$err")
  rc=$?
  set -e
  if [[ -s "$err" ]]; then
    grep -v -F -e "Authorization:" -e "$PASSWORD" "$err" >&2 || true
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

read -r root_rc root_code < <(request "${css_base}")
finish_http "$root_rc" "$root_code"
read -r cat_rc cat_code < <(request "${css_base}_cat/indices?v")
finish_http "$cat_rc" "$cat_code"
echo reachable+auth
