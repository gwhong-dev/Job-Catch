# Registers the Windows Task Scheduler task that runs pc-trigger.ps1 every day at 06:30.
# Wakes the PC from sleep, and runs as soon as possible if 06:30 was missed (PC off or asleep).
# Needs: gh CLI logged in (gh auth status). Remove with: Unregister-ScheduledTask JobCatchDaily
# ProgramData, not LOCALAPPDATA: Task Scheduler fails (0xFFFD0000) on a non-ASCII user folder path
$dir = Join-Path $env:ProgramData 'JobCatch'
New-Item -ItemType Directory -Force $dir | Out-Null
$script = Join-Path $dir 'pc-trigger.ps1'
Copy-Item -Force (Join-Path $PSScriptRoot 'pc-trigger.ps1') $script

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At '06:30'
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
Register-ScheduledTask -TaskName 'JobCatchDaily' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Job-Catch: start the daily GitHub workflow at 06:30 KST' -Force | Out-Null
Get-ScheduledTask JobCatchDaily | Select-Object TaskName, State
