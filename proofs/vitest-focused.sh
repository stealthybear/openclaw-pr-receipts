#!/usr/bin/env bash
# Install pinned dependencies and run a strictly validated list of focused vitest files.
set -euo pipefail

[[ -n "${PROOF_TESTS:-}" && "$PROOF_TESTS" != "none" ]] || {
  echo "error: PROOF_TESTS must list one or more repo-relative test files"
  exit 1
}

read -r -a files <<< "$PROOF_TESTS"
for f in "${files[@]}"; do
  [[ -f "$f" ]] || { echo "error: test file not found in checkout: $f"; exit 1; }
done

echo "== system"
uname -a
node --version
pnpm --version

echo "== install"
t0=$(date +%s)
pnpm install --frozen-lockfile
t1=$(date +%s)
echo "install exit=0 after $((t1 - t0))s"

echo "== focused vitest (${#files[@]} files)"
t2=$(date +%s)
set +e
pnpm exec vitest run "${files[@]}" 2>&1 | tee "$PROOF_OUT/vitest.log"
rc=${PIPESTATUS[0]}
set -e
t3=$(date +%s)
echo "vitest exit=$rc files=${#files[@]} after $((t3 - t2))s"
exit "$rc"
