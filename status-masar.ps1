# Reports what is running: PostgreSQL, the account server (8780), the job worker and the studio (8770).
# Changes nothing. Exit code 1 when a part is down.
$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot 'masar-server\.venv-server\Scripts\python.exe'
function Probe($url){try{Invoke-RestMethod $url -TimeoutSec 3}catch{$null}}
$rows=@()
function Row($part,$ok,$detail){$script:rows+=[pscustomobject]@{Part=$part;State=$(if($ok){'OK'}else{'DOWN'});Detail=$detail}}

$service=Get-Service 'postgresql-x64-17' -ErrorAction SilentlyContinue
Row 'PostgreSQL' ($service -and $service.Status -eq 'Running') $(if($service){"$($service.Status), startup $($service.StartType)"}else{'service postgresql-x64-17 not found'})

$accounts=Probe 'http://127.0.0.1:8780/api/auth/csrf'
Row 'Account server 8780' ($accounts -and $accounts.csrf_token) $(if($accounts){'answers'}else{'no answer; log: masar-server\var\server.log'})

$workers=@(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {$_.ExecutablePath -eq $python -and $_.CommandLine -match 'manage\.py\W+run_jobs'})
Row 'Job worker' ($workers.Count -eq 1) $(if($workers.Count -eq 1){"process $($workers[0].ProcessId)"}else{"$($workers.Count) processes; log: masar-server\var\worker.log"})

$studio=Probe 'http://127.0.0.1:8770/api/generation'
Row 'Studio 8770' ($null -ne $studio) $(if($studio){"FLUX available: $($studio.available); computing now: $($studio.processing)"}else{'no answer; log: flux-studio\server-errors.log'})

$rows | Format-Table -AutoSize
if($rows.State -contains 'DOWN'){exit 1}
