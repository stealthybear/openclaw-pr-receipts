#!/usr/bin/env bash
set -euo pipefail
actual="$(git rev-parse HEAD)"
[[ "$actual" == "$UPSTREAM_REF" ]] || {
  echo "Wrong checkout: $actual != $UPSTREAM_REF"
  exit 1
}
echo "checkout $actual"
case "${RUNNER_OS:-}" in
  Linux) expected="linux" ;;
  macOS) expected="darwin" ;;
  Windows) expected="win32" ;;
  *)
    echo "Unknown RUNNER_OS: ${RUNNER_OS:-}"
    exit 1
    ;;
esac
EXPECTED_PLATFORM="$expected" node -e '
const assert = require("node:assert/strict");
assert.equal(process.platform, process.env.EXPECTED_PLATFORM);
assert.equal(require("./package.json").name, "openclaw");
console.log("2 checks passed: platform=" + process.platform + " package=openclaw", process.version);
'
