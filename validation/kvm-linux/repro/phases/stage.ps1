# Phase "stage": boots with the QEMU standard VGA only (no virtio GPU, no host GPU).
# Records the disabled baseline and stages the Yttrium driver package in the driver store.
param([string]$Payload, [string]$Out)
$ErrorActionPreference = 'Stop'
. (Join-Path $Payload 'wvg\common.ps1')

Save-Output 'os.txt' { Get-CimInstance Win32_OperatingSystem | Format-List Caption, Version, BuildNumber, OSArchitecture }
Save-Output 'bcdedit.txt' { bcdedit /enum '{current}' }
Save-Output 'certs.txt' { Get-ChildItem Cert:\LocalMachine\Root, Cert:\LocalMachine\TrustedPublisher | Where-Object Subject -match 'Virto|VirtIO' | Format-List PSParentPath, Subject, Thumbprint, NotAfter }
Save-Output 'power.txt' { powercfg /a; reg query 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power' /v HiberbootEnabled }
Save-DisplayState 'baseline'

Invoke-Probe 'baseline-list' @('--list-adapters', '--environment', 'vm')
Invoke-Probe 'baseline-vendor-1af4' @('--environment', 'vm', '--vendor', '0x1af4')
Invoke-Probe 'baseline-any' @('--environment', 'vm')
Assert-ProbeExit 'baseline-list' 0
Assert-ProbeExit 'baseline-vendor-1af4' 3
Assert-ProbeExit 'baseline-any' 3

$inf = Join-Path $Payload 'wvg\driver\Win11\amd64\viogpu3d.inf'
& pnputil /add-driver $inf | Out-File -Encoding utf8 (Join-Path $Out 'pnputil-add.txt')
$driverExit = $LASTEXITCODE
"exit=$driverExit" | Out-File -Append -Encoding utf8 (Join-Path $Out 'pnputil-add.txt')
if ($driverExit -ne 0) { throw "driver staging failed with exit $driverExit" }
Save-Output 'pnputil-drivers.txt' { pnputil /enum-drivers /class Display }
Save-DisplayState 'staged'

'ok' | Out-File -Encoding ascii (Join-Path $Out 'done.flag')
shutdown /s /t 5 /f
