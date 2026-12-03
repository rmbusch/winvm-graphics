# Phase "trial-*": boots with virtio-vga-gl (blob, venus, hostmem) backed by the host GPU.
# Waits for the staged Yttrium driver to bind, runs the D3D11 probe against the virtio
# PCI vendor, collects guest-side driver evidence, then shuts down. One restart allowed.
param([string]$Payload, [string]$Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $Payload 'wvg\common.ps1')
$log = Join-Path $Out 'trial-log.txt'
function Note([string]$Text) { "$(Get-Date -Format o) $Text" | Out-File -Append -Encoding utf8 $log }

Note "boot; uptime_s=$([math]::Round((Get-CimInstance Win32_OperatingSystem).LastBootUpTime.Subtract((Get-Date)).TotalSeconds * -1))"
$deadline = (Get-Date).AddSeconds(240)
$ok = $false
do {
    $dev = Get-PnpDevice -Class Display -PresentOnly -ErrorAction SilentlyContinue | Where-Object InstanceId -match 'VEN_1AF4&DEV_1050' | Select-Object -First 1
    if ($dev) {
        $svc = (Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName DEVPKEY_Device_Service -ErrorAction SilentlyContinue).Data
        $problem = (Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName DEVPKEY_Device_ProblemCode -ErrorAction SilentlyContinue).Data
        if ($dev.Status -eq 'OK' -and $svc -eq 'viogpu3d') { $ok = $true; break }
    }
    Start-Sleep -Seconds 5
} while ((Get-Date) -lt $deadline)
$suffix = if (Test-Path (Join-Path $Out 'restarted.flag')) { 'boot2' } else { 'boot1' }
Note "device_ok=$ok status=$($dev.Status) service=$svc problem=$problem"
Save-DisplayState $suffix

if (-not $ok -and -not (Test-Path (Join-Path $Out 'restarted.flag'))) {
    'restart' | Out-File -Encoding ascii (Join-Path $Out 'restarted.flag')
    Note 'driver not ready; restarting once'
    shutdown /r /t 5 /f
    exit 0
}

Note (Invoke-Probe 'vm-list' @('--list-adapters', '--environment', 'vm'))
Note (Invoke-Probe 'vm-vendor-1af4' @('--environment', 'vm', '--vendor', '0x1af4') -TimeoutSeconds 600)
if (Test-Path 'C:\wvg\bin\d3d11-present.exe') {
    Note (Invoke-Probe 'present-help' @('--help') -Tool 'd3d11-present.exe' -TimeoutSeconds 60)
    Note (Invoke-Probe 'present-960x540' @('--vendor', '0x1af4', '--width', '960', '--height', '540') -Tool 'd3d11-present.exe' -TimeoutSeconds 300)
}

Save-Output 'pnputil-devices.txt' { pnputil /enum-devices /class Display /drivers }
Save-Output 'system-events.txt' {
    $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $boot } -ErrorAction SilentlyContinue |
        Where-Object { $_.ProviderName -match 'viogpu|Display|dxgkrnl|Kernel-PnP' -or $_.Level -le 2 } |
        Select-Object -First 80 | Format-List TimeCreated, ProviderName, Id, LevelDisplayName, Message
}
$dx = Start-Process -FilePath dxdiag.exe -ArgumentList @('/t', (Join-Path $Out 'dxdiag.txt')) -PassThru
if (-not $dx.WaitForExit(180000)) { $dx.Kill(); Note 'dxdiag timeout' } else { Note 'dxdiag done' }

if (-not $ok) { throw 'Yttrium display device did not start after restart' }
Assert-ProbeExit 'vm-list' 0
Assert-ProbeExit 'vm-vendor-1af4' 0
Note 'trial complete'
'ok' | Out-File -Encoding ascii (Join-Path $Out 'done.flag')
shutdown /s /t 5 /f
