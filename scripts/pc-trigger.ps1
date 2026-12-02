# Starts the daily Job-Catch workflow from this PC (GitHub's own schedule runs hours late).
# Run by Windows Task Scheduler at 06:30. The workflow sends at most one mail per KST day,
# so a duplicate start (GitHub schedule, manual run) is skipped safely.
# Kept ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page.
$ErrorActionPreference = 'Continue'
# ProgramData, not LOCALAPPDATA: Task Scheduler fails (0xFFFD0000) on a non-ASCII user folder path
$dir = Join-Path $env:ProgramData 'JobCatch'
New-Item -ItemType Directory -Force $dir | Out-Null
$log = Join-Path $dir 'trigger.log'
function Write-Log($text) { Add-Content -Path $log -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $text) }

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Write-Log 'gh not found on PATH'; exit 1 }

# Right after waking from sleep the network may not be up yet: try for about 10 minutes.
for ($try = 1; $try -le 20; $try++) {
    $out = & gh workflow run daily.yml --repo gwhong-dev/Job-Catch --ref main 2>&1
    if ($LASTEXITCODE -eq 0) { Write-Log "started (try $try)"; exit 0 }
    Write-Log "try $try failed: $(($out | Out-String).Trim() -replace '\s+', ' ')"
    Start-Sleep -Seconds 30
}
Write-Log 'gave up'
exit 1
