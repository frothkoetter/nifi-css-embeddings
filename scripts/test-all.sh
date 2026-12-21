#!/usr/bin/env bash
# Run the CSS and Azure checks and print one summary line.
set -u

script_dir=$(cd "$(dirname "$0")" && pwd)
css_out=$(mktemp)
embed_out=$(mktemp)
css_err=$(mktemp)
embed_err=$(mktemp)
cleanup() {
  rm -f "$css_out" "$embed_out" "$css_err" "$embed_err"
}
trap cleanup EXIT

set +e
"$script_dir/test-css.sh" >"$css_out" 2>"$css_err"
css_rc=$?
"$script_dir/test-embed-and-index.sh" >"$embed_out" 2>"$embed_err"
embed_rc=$?
set -e

cat "$css_out"
cat "$css_err" >&2
cat "$embed_out"
cat "$embed_err" >&2

css_line=$(tr '\n' ' ' < "$css_out" | sed 's/[[:space:]]*$//')
embed_line=$(tr '\n' ' ' < "$embed_out" | sed 's/[[:space:]]*$//')
echo "summary: css=${css_line} exit=${css_rc}; embed=${embed_line} exit=${embed_rc}"

if [[ "$css_rc" -ne 0 || "$embed_rc" -ne 0 ]]; then
  exit 1
fi
exit 0
