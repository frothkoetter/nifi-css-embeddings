#!/usr/bin/env bash
# GET the CSS root and index list. Secrets come from the environment only.
# CSS_HOST is the hostname only, for example:
# triton-css-master2.se-sandb.a465-9q4k.cloudera.site
# The script builds "https://${CSS_HOST}:9200/". Set CSS_URL to use a full URL instead.
set -euo pipefail

if [[ -z "${USERNAME:-}" ]]; then
  echo "error: USERNAME is empty"
  exit 1
fi
if [[ -z "${PASSWORD:-}" ]]; then
  echo "error: PASSWORD is empty"
  exit 1
fi

if [[ -z "${CSS_URL:-}" && -z "${CSS_HOST:-}" ]]; then
  echo "error: CSS_HOST is empty"
  exit 1
fi
if [[ -z "${CSS_URL:-}" && ( "${CSS_HOST}" == *":"* || "${CSS_HOST}" == *"/"* || "${CSS_HOST}" == *" "* ) ]]; then
  echo "error: CSS_HOST must be a hostname only, with no scheme or port"
  exit 1
fi

request() {
  local path="$1"
  local err rc code
  err=$(mktemp)
  set +e
  if [[ -n "${CSS_URL:-}" ]]; then
    code=$(curl -vk --max-time 20 --silent --show-error --output /dev/null \
      --write-out '%{http_code}' \
      -u "${USERNAME}:${PASSWORD}" \
      "${CSS_URL%/}${path}" \
      2>"$err")
  else
    code=$(curl -vk --max-time 20 --silent --show-error --output /dev/null \
      --write-out '%{http_code}' \
      -u "${USERNAME}:${PASSWORD}" \
      "https://${CSS_HOST}:9200${path}" \
      2>"$err")
  fi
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

read -r root_rc root_code < <(request "/")
finish_http "$root_rc" "$root_code"
read -r cat_rc cat_code < <(request "/_cat/indices?v")
finish_http "$cat_rc" "$cat_code"
echo reachable+auth
