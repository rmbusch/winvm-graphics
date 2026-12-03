# Find the phase CD at logon. The driver trial may request one guest restart.
$ErrorActionPreference = 'Stop'
$root = 'C:\wvg'
New-Item -ItemType Directory -Force "$root\logs" | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
Start-Transcript -Path "$root\logs\agent-$stamp.log" -Force | Out-Null

try {
    $payload = $null
    for ($i = 0; $i -lt 60 -and -not $payload; $i++) {
        foreach ($disk in Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=5') {
            if ($disk.DeviceID -and (Test-Path "$($disk.DeviceID)\wvg\phase.ps1")) {
                $payload = "$($disk.DeviceID)\."
                break
            }
        }
        if (-not $payload) { Start-Sleep -Seconds 2 }
    }
    if (-not $payload) { 'no phase payload attached'; exit 0 }

    $phase = (Get-Content "$payload\wvg\phase.txt" -TotalCount 1).Trim()
    if ($phase -cnotmatch '\A[a-z0-9][a-z0-9-]{0,39}\z' -or $phase -in 'base', 'install') {
        throw 'invalid phase name'
    }
    $out = "$root\out\$phase"
    New-Item -ItemType Directory -Force $out | Out-Null
    if (Test-Path "$out\done.flag") {
        "phase $phase already complete; shutting down"
        shutdown /s /t 5 /f
        exit 0
    }
    "running phase $phase from $payload"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$payload\wvg\phase.ps1" -Payload $payload -Out $out *>> "$out\phase-console.log"
    if ($LASTEXITCODE -ne 0) { throw "phase $phase exited with $LASTEXITCODE" }
} catch {
    if ($out) { $_ | Out-String | Out-File -Encoding utf8 "$out\failed.flag" }
    shutdown /s /t 5 /f
    throw
} finally {
    Stop-Transcript | Out-Null
}
