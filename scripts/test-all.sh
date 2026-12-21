#!/usr/bin/env bash
# Run the CSS and Azure checks and print one summary line.
set -u

script_dir=$(cd "$(dirname "$0")" && pwd)
css_out=$(mktemp)
azure_out=$(mktemp)
css_err=$(mktemp)
azure_err=$(mktemp)
cleanup() {
  rm -f "$css_out" "$azure_out" "$css_err" "$azure_err"
}
trap cleanup EXIT

set +e
"$script_dir/test-css.sh" >"$css_out" 2>"$css_err"
css_rc=$?
"$script_dir/test-azure-embeddings.sh" >"$azure_out" 2>"$azure_err"
azure_rc=$?
set -e

cat "$css_out"
cat "$css_err" >&2
cat "$azure_out"
cat "$azure_err" >&2

css_line=$(tr '\n' ' ' < "$css_out" | sed 's/[[:space:]]*$//')
azure_line=$(tr '\n' ' ' < "$azure_out" | sed 's/[[:space:]]*$//')
echo "summary: css=${css_line} exit=${css_rc}; azure=${azure_line} exit=${azure_rc}"

if [[ "$css_rc" -ne 0 || "$azure_rc" -ne 0 ]]; then
  exit 1
fi
exit 0
