# Install pinned dependencies and run a strictly validated list of focused vitest files on Windows.
$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($env:PROOF_TESTS) -or $env:PROOF_TESTS -eq 'none') {
  throw 'PROOF_TESTS must list one or more repo-relative test files'
}

[string[]]$files = @($env:PROOF_TESTS -split '\s+' | Where-Object { $_ -ne '' })
foreach ($f in $files) {
  if (-not (Test-Path -LiteralPath $f -PathType Leaf)) {
    throw "Test file not found in checkout: $f"
  }
}

Write-Host '== system'
(Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber | Format-List | Out-String).Trim()
node --version
pnpm --version

Write-Host '== install'
$sw = [Diagnostics.Stopwatch]::StartNew()
pnpm install --frozen-lockfile --prefer-offline
$install = $LASTEXITCODE
if ($install -ne 0) {
  Write-Host ("install attempt 1 failed (exit={0}); retrying once after 5s" -f $install)
  Start-Sleep -Seconds 5
  pnpm install --frozen-lockfile
  $install = $LASTEXITCODE
}
Write-Host ("install exit={0} after {1:n0}s" -f $install, $sw.Elapsed.TotalSeconds)
if ($install) { exit $install }

Write-Host ("== focused vitest ({0} files)" -f $files.Count)
$sw.Restart()
pnpm test @files 2>&1 | Tee-Object -FilePath (Join-Path $env:PROOF_OUT 'vitest.log')
$code = $LASTEXITCODE
Write-Host ("vitest exit={0} files={1} after {2:n0}s" -f $code, $files.Count, $sw.Elapsed.TotalSeconds)
exit $code
