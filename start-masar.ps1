# Starts the account server (8780) if needed, then (re)starts the job worker and the studio (8770). PostgreSQL must be running.
$ErrorActionPreference='Stop'
$server=Join-Path $PSScriptRoot 'masar-server'
$python=Join-Path $server '.venv-server\Scripts\python.exe'
if(-not (Test-Path $python)){throw 'The account server environment is missing: see masar-server\README.md.'}
$service=Get-Service 'postgresql-x64-17' -ErrorAction SilentlyContinue
# Right after sign-in an automatic service may still be starting: give it time. A manual one that is stopped stays stopped.
if($service -and $service.Status -ne 'Running' -and $service.StartType -eq 'Automatic'){try{$service.WaitForStatus('Running',[TimeSpan]::FromSeconds(90))}catch{}}
if($service -and $service.Status -ne 'Running'){throw 'PostgreSQL is stopped. In an administrator PowerShell run: Start-Service postgresql-x64-17 (install-masar-autostart.ps1 makes it start with Windows).'}
function Test-Accounts{try{(Invoke-RestMethod 'http://127.0.0.1:8780/api/auth/csrf' -TimeoutSec 2).csrf_token -ne $null}catch{$false}}
if(-not (Test-Accounts)){
    $logs=Join-Path $server 'var'
    New-Item -ItemType Directory -Force $logs | Out-Null
    Start-Process -FilePath $python -ArgumentList 'manage.py','runserver','127.0.0.1:8780' -WorkingDirectory $server -WindowStyle Hidden -RedirectStandardOutput "$logs\server-stdout.log" -RedirectStandardError "$logs\server-stderr.log"
    for($i=0;$i -lt 150 -and -not (Test-Accounts);$i++){Start-Sleep -Milliseconds 200}
    if(-not (Test-Accounts)){throw 'The account server did not start: see masar-server\var\server-stderr.log.'}
}
Write-Output 'Account server ready on 127.0.0.1:8780.'
& (Join-Path $server 'restart-worker.ps1')
& (Join-Path $PSScriptRoot 'flux-studio\restart-server.ps1')
