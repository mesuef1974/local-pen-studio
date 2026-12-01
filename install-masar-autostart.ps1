# Run once, from the repository root, in an administrator PowerShell. Makes Masar start by itself:
# PostgreSQL starts with Windows, and a scheduled task runs start-masar.ps1 when this user signs in.
# -Remove deletes the task again; the PostgreSQL startup type is left as it is.
param([switch]$Remove)
$ErrorActionPreference='Stop'
$task='Masar start'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent()
if(-not ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Run this in an administrator PowerShell.'}
if($Remove){
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Task '$task' removed."
    return
}
$script=Join-Path $PSScriptRoot 'start-masar.ps1'
if(-not (Test-Path $script)){throw 'start-masar.ps1 is not beside this script.'}
Set-Service 'postgresql-x64-17' -StartupType Automatic
$action=New-ScheduledTaskAction -Execute (Get-Command pwsh).Source -Argument "-NoProfile -WindowStyle Hidden -File `"$script`"" -WorkingDirectory $PSScriptRoot
$trigger=New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
# The task runs as the signed-in user without elevation: the servers need no administrator rights.
$principal=New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
# Task Scheduler's defaults refuse to start a task on battery and stop it when the charger is unplugged: a laptop needs both off.
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Output "PostgreSQL now starts with Windows, and the task '$task' runs start-masar.ps1 at sign-in."
