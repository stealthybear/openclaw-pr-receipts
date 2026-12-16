# Smoke test: install OpenClaw at an exact commit on Windows and run focused Windows path/sandbox tests.
$ErrorActionPreference = 'Stop'

Write-Host '== system'
(Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber | Format-List | Out-String).Trim()
Write-Host ("logical processors: {0}; RAM GB: {1:n1}" -f [Environment]::ProcessorCount, ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB))
node --version
pnpm --version

Write-Host '== install'
$sw = [Diagnostics.Stopwatch]::StartNew()
pnpm install --frozen-lockfile
$install = $LASTEXITCODE
Write-Host ("install exit {0} after {1:n0} s" -f $install, $sw.Elapsed.TotalSeconds)
if ($install) { exit $install }

Write-Host '== Windows-specific tests'
$tests = @(
  'src/agents/sandbox-paths.windows-drive-resolve.test.ts',
  'src/agents/sessions/tools/path-utils.windows.test.ts',
  'src/agents/agent-tools.read.windows.test.ts'
)
$sw.Restart()
pnpm exec vitest run @tests 2>&1 | Tee-Object -FilePath (Join-Path $env:PROOF_OUT 'vitest.log')
$code = $LASTEXITCODE
Write-Host ("vitest exit {0} after {1:n0} s" -f $code, $sw.Elapsed.TotalSeconds)
exit $code
