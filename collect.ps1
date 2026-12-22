param([Parameter(Mandatory=$true)][string]$RankDate)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
if (!$env:FASTMOSS_OPENAPI_SECRET) {
    $env:FASTMOSS_OPENAPI_SECRET=[Environment]::GetEnvironmentVariable('FASTMOSS_OPENAPI_SECRET','User')
}
if (!$env:FASTMOSS_OPENAPI_SECRET) {throw 'Missing FASTMOSS_OPENAPI_SECRET'}
& "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\scripts\collect_day.py" $RankDate
if ($LASTEXITCODE) {throw 'Collection failed'}
