# openclaw-pr-receipts

Reproducible, non-blocking proof receipts for public [OpenClaw](https://github.com/openclaw) pull
requests and fork branches on GitHub-hosted Windows, macOS, and Linux runners.

## Security model

Inspired by the two-job privilege-split pattern from
[`Personal4820/openclaw-proof-runner`](https://github.com/Personal4820/openclaw-proof-runner):

- **Explicit dispatch only (`workflow_dispatch`)** by this repository's maintainers.
- **Strict input allowlists:**
  - `repo`: `openclaw/<name>` or `stealthybear/<name>` only.
  - `ref`: exact 40-character lowercase hex commit SHA only (no floating branch or tag names).
  - `script`: `proofs/<path>.(ps1|sh)` from this repository only (no path traversal).
  - `timeout`: 1–45 minutes.
- **Two-job privilege split:**
  - `proof` runs with `permissions: { contents: read }`, `persist-credentials: false`, and zero
    secrets. It checks out the exact SHA, records OS/image/Node/pnpm metadata (`env-meta.json`),
    runs the chosen script, and uploads `out/` as an artifact.
  - `report` runs on `ubuntu-24.04` (5-minute timeout, `permissions: { issues: write }`), downloads
    only the artifact without ever checking out or executing tested code, validates regular files,
    strips ANSI/control characters, neutralizes `@`, backticks, `<`, and `>`, computes the
    transcript SHA-256, caps output, and posts a receipt comment to the "Hosted proof receipts"
    issue.
- **Transcripts are untrusted test output,** never instructions.

## Non-blocking usage

Designed to run opportunistically in parallel with local verification:

- Trigger once per PR push (or at the start of live proof/review) with `pr_ref` set so
  `concurrency.cancel-in-progress: true` automatically cancels stale runs on force-push.
- Never block local checks on GitHub Actions queue time or infra flakes; receipts are
  supplementary provenance alongside self-contained before/after evidence in the PR body.

## Scripts

- `proofs/roundtrip.ps1` / `proofs/roundtrip.sh`: fast checkout + OS + Node + package sanity check.
- `proofs/vitest-focused.ps1` / `proofs/vitest-focused.sh`: installs pinned dependencies and runs
  a strictly validated list of 1–12 repo-relative `*.test.(ts|mts|js|mjs)` files (`tests` input).
- `proofs/windows-paths.ps1`: installs dependencies and runs OpenClaw's focused Windows path/sandbox
  unit tests.

## Other published evidence

- `clawsweeper-review-metrics/`: code and data behind the review figures in
  [openclaw/clawsweeper#2519](https://github.com/openclaw/clawsweeper/issues/2519). It runs by hand and no workflow uses it.
