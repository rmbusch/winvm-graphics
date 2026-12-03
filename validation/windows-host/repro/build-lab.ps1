<#
.SYNOPSIS
  Build a disposable, offline Windows 11 guest for VMware Workstation 17.5 graphics tests.

.DESCRIPTION
  Creates <LabDir> containing an 80 GB growable NVMe disk, a VMX with no network adapter,
  and a small answer-media ISO (autounattend.xml + lab-setup.ps1). The guest installs
  Windows 11 Pro unattended (BIOS/MBR, TPM/Secure Boot/RAM/CPU checks bypassed, generic
  non-activating key), auto-logs on a local administrator, installs VMware Tools from the
  Workstation windows.iso (which carries the SVGA WDDM driver) and reboots.
  The guest password is random and stored only in <LabDir>\guest-credentials.txt
  (ACL restricted to the current user). Nothing here is downloaded.

  You supply the Windows 11 ISO. This script does not start the VM unless -Start is given.
#>
param(
  [Parameter(Mandatory)][string]$LabDir,
  [Parameter(Mandatory)][string]$WindowsIso,
  [string]$WorkstationDir = "${env:ProgramFiles(x86)}\VMware\VMware Workstation",
  [int]$MemoryMB = 8192,
  [int]$Cpus = 4,
  [switch]$Start
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$toolsIso = Join-Path $WorkstationDir 'windows.iso'
foreach ($p in $WindowsIso, $toolsIso, (Join-Path $WorkstationDir 'vmrun.exe')) { if (-not (Test-Path $p)) { throw "missing: $p" } }
if (Test-Path (Join-Path $LabDir '*.vmx')) { throw "$LabDir already contains a VM; choose a new folder" }
New-Item -ItemType Directory -Force (Join-Path $LabDir 'media\iso-root'), (Join-Path $LabDir 'results') | Out-Null

# Random guest password, private to this user.
$chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'
$rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $b = [byte[]]::new(20); $rng.GetBytes($b)
$pw = -join ($b | % { $chars[$_ % $chars.Length] })
$cred = Join-Path $LabDir 'guest-credentials.txt'
Set-Content $cred "user=labadmin`npassword=$pw" -NoNewline
icacls $cred /inheritance:r /grant:r "${env:USERNAME}:F" | Out-Null

# Answer media.
$root = Join-Path $LabDir 'media\iso-root'
$xml = (Get-Content (Join-Path $here 'autounattend.xml.in') -Raw).Replace('__LAB_PASSWORD__', $pw)
[xml]$xml | Out-Null
[IO.File]::WriteAllText((Join-Path $root 'autounattend.xml'), $xml, [Text.UTF8Encoding]::new($false))
Copy-Item (Join-Path $here 'lab-setup.ps1') $root
& (Join-Path $WorkstationDir 'mkisofs.exe') -quiet -J -r -V LABMEDIA -o (Join-Path $LabDir 'media\lab-media.iso') $root
if ($LASTEXITCODE) { throw 'mkisofs failed' }

# Disk and VMX.
& (Join-Path $WorkstationDir 'vmware-vdiskmanager.exe') -c -s 80GB -a lsilogic -t 0 (Join-Path $LabDir 'winvm-graphics-lab.vmdk') | Out-Null
if ($LASTEXITCODE) { throw 'vmware-vdiskmanager failed' }
$vmx = (Get-Content (Join-Path $here 'lab.vmx.in') -Raw).
  Replace('__WINDOWS_ISO__', (Resolve-Path $WindowsIso).Path).
  Replace('__TOOLS_ISO__', $toolsIso).
  Replace('__MEMORY_MB__', "$MemoryMB").
  Replace('__CPUS__', "$Cpus")
$vmxPath = Join-Path $LabDir 'winvm-graphics-lab.vmx'
[IO.File]::WriteAllText($vmxPath, $vmx, [Text.UTF8Encoding]::new($false))
Copy-Item (Join-Path $here 'run-3d-case.ps1') $LabDir

if ($Start) { & (Join-Path $WorkstationDir 'vmrun.exe') -T ws start $vmxPath nogui }
"Lab ready: $vmxPath"
"Install takes ~20 min; it is done when 'vmrun checkToolsState' reports running or installed."
