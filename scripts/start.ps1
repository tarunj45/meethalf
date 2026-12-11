$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (Test-Path '.venv\Scripts\python.exe') {
    $MeetHalfPython = '.venv\Scripts\python.exe'
} else {
    $MeetHalfPython = 'python'
    if (Test-Path '.venv\packages') {
        $env:PYTHONPATH = '.venv\packages;.venv\tools'
    }
}
$MeetHalfOptions = @('-m', 'uvicorn', 'meethalf.app:app', '--host', '127.0.0.1', '--port', '8000', '--no-access-log')
$MeetHalfMailpit = $null
if (Test-Path '.env') {
    $MeetHalfOptions += @('--env-file', '.env')
} elseif (!$env:SMTP_HOST -and (Test-Path '.venv\mailpit\mailpit.exe')) {
    $env:SMTP_HOST = '127.0.0.1'
    $env:SMTP_PORT = '1025'
    $env:SMTP_TLS = '0'
    $MeetHalfMailpit = Start-Process -FilePath '.venv\mailpit\mailpit.exe' -ArgumentList '--listen','127.0.0.1:8025','--smtp','127.0.0.1:1025','--max-age','1h' -WindowStyle Hidden -PassThru
}
try {
    & $MeetHalfPython @MeetHalfOptions
    exit $LASTEXITCODE
} finally {
    if ($MeetHalfMailpit -and !$MeetHalfMailpit.HasExited) {
        Stop-Process -Id $MeetHalfMailpit.Id
    }
}
