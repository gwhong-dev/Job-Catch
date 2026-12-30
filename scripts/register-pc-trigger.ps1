# Registers the Windows Task Scheduler task that runs pc-trigger.ps1:
#   every day at 06:30 from 2027-02-22 (collects quietly, no mail)
#   every Monday at 18:00 from 2027-03-01 (sends the weekly mail)
# Wakes the PC from sleep, and runs as soon as possible if a start was missed (PC off or asleep).
# Runs only while you are logged on (sleep or a locked screen is fine; logged off is not): gh keeps
# its login in your keyring, which a logged-off task cannot read. Missed runs start at your next logon.
# Needs: gh CLI logged in (gh auth status). Remove with: Unregister-ScheduledTask JobCatchDaily
# ProgramData, not LOCALAPPDATA: Task Scheduler fails (0xFFFD0000) on a non-ASCII user folder path
$dir = Join-Path $env:ProgramData 'JobCatch'
New-Item -ItemType Directory -Force $dir | Out-Null
$script = Join-Path $dir 'pc-trigger.ps1'
Copy-Item -Force (Join-Path $PSScriptRoot 'pc-trigger.ps1') $script

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = @(
    (New-ScheduledTaskTrigger -Daily -At ([datetime]'2027-02-22T06:30:00')),
    (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At ([datetime]'2027-03-01T18:00:00'))
)
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName 'JobCatchDaily' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Job-Catch: start the GitHub workflow daily at 06:30 KST (collect) and Mondays at 18:00 KST (weekly mail)' -Force | Out-Null
Get-ScheduledTask JobCatchDaily | Select-Object TaskName, State
