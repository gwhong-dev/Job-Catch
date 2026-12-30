# Starts the Job-Catch workflow from this PC (GitHub's own schedule runs hours late).
# Run by Windows Task Scheduler daily at 06:30 and Mondays at 18:00. The workflow sends at most one mail per week,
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
    # GitHub turns off schedules in public repos after 60 days without activity: turn it back on.
    # A workflow the owner disabled by hand (disabled_manually) stays off.
    $state = "$(& gh api repos/gwhong-dev/Job-Catch/actions/workflows/daily.yml --jq .state 2>$null)".Trim()
    if ($state -eq 'disabled_manually') { Write-Log 'workflow is turned off by hand: not started'; exit 0 }
    if ($state -eq 'disabled_inactivity') {
        & gh workflow enable daily.yml --repo gwhong-dev/Job-Catch 2>&1 | Out-Null
        Write-Log 'workflow was off for inactivity: turned on'
    }
    $out = & gh workflow run daily.yml --repo gwhong-dev/Job-Catch --ref main 2>&1
    if ($LASTEXITCODE -eq 0) { Write-Log "started (try $try)"; exit 0 }
    Write-Log "try $try failed: $(($out | Out-String).Trim() -replace '\s+', ' ')"
    Start-Sleep -Seconds 30
}
Write-Log 'gave up'
exit 1
