<#
  winvm-graphics-lab host driver: run one graphics case against the lab VM.
  -Mode enabled|disabled  sets mks.enable3d, cold-boots the VM, then in the guest runs:
    * Win32_VideoController dump + dxdiag /x (adapter vendor, DDI, feature levels)
    * d3d11-probe.exe --list-adapters, then --environment vm --vendor 0x15ad   (offscreen, JSON)
    * d3d11-present.exe --vendor 0x15ad --width 960 --height 540               (windowed, JSON)
  Host evidence (vmware.log, fresh mksSandbox.log, screenshot) goes to results\<mode>-<stamp>\.
  All guest commands go through cmd.exe so stdout/stderr/exit codes are captured as files.
#>
param(
  [Parameter(Mandatory)][ValidateSet('enabled','disabled')][string]$Mode,
  [Parameter(Mandatory)][string]$GuestBuild,   # folder holding d3d11-probe.exe and d3d11-present.exe
  [string]$Vendor = '0x15ad',
  [switch]$SkipPresent
)
$ErrorActionPreference = 'Stop'
$lab   = $PSScriptRoot
$vmx   = Join-Path $lab 'winvm-graphics-lab.vmx'
$vmrun = "${env:ProgramFiles(x86)}\VMware\VMware Workstation\vmrun.exe"
$cred  = @{}; Get-Content (Join-Path $lab 'guest-credentials.txt') | % { $k,$v = $_ -split '=',2; $cred[$k]=$v }
$g     = @('-gu', $cred.user, '-gp', $cred.password)
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out   = Join-Path $lab "results\$Mode-$stamp"; New-Item -ItemType Directory -Force $out | Out-Null
function Log($m) { $l = "$(Get-Date -Format o) $m"; Write-Host $l; Add-Content (Join-Path $out 'host-run.log') $l }
function Running { (& $vmrun -T ws list) -match [regex]::Escape($vmx) }
function GuestCmd([string]$line) {   # cmd /v:on /c <line> in the interactive desktop session; waits for exit
  $r = & $vmrun -T ws @g runProgramInGuest $vmx -activeWindow -interactive 'C:\Windows\System32\cmd.exe' "/v:on /c $line" 2>&1
  "$r"
}
function Pull([string]$name) { & $vmrun -T ws @g CopyFileFromGuestToHost $vmx "C:\lab\run\$name" (Join-Path $out $name) 2>&1 | Out-Null }

# 1. Power off and set mks.enable3d.
if (Running) {
  Log 'stopping VM (soft)'; & $vmrun -T ws stop $vmx soft 2>&1 | Out-Null
  for ($i=0; $i -lt 60 -and (Running); $i++) { Start-Sleep 5 }
  if (Running) { Log 'soft stop timed out; hard stop'; & $vmrun -T ws stop $vmx hard | Out-Null }
}
$val = if ($Mode -eq 'enabled') { 'TRUE' } else { 'FALSE' }
$text = Get-Content $vmx -Raw
$text = if ($text -match '(?m)^mks\.enable3d\s*=') { $text -replace '(?m)^mks\.enable3d\s*=.*$', "mks.enable3d = `"$val`"" } else { $text + "mks.enable3d = `"$val`"`r`n" }
Set-Content $vmx $text -NoNewline
Log "mks.enable3d = $val"

# 2. Boot; ready = Tools responding (state 'running' or 'installed') and explorer.exe present.
$bootTime = Get-Date
& $vmrun -T ws start $vmx nogui | Out-Null; if ($LASTEXITCODE) { throw 'vmrun start failed' }; Log 'started'
$ready = $false
for ($i=0; $i -lt 120 -and -not $ready; $i++) {
  Start-Sleep 5
  if ((& $vmrun -T ws checkToolsState $vmx) -match 'running|installed') {
    $ready = [bool]((& $vmrun -T ws @g listProcessesInGuest $vmx 2>&1) -match 'explorer\.exe')
  }
}
if (-not $ready) { throw 'guest desktop not ready after 10 minutes' }
Start-Sleep 20; Log 'guest desktop ready'

& $vmrun -T ws @g deleteDirectoryInGuest $vmx 'C:\lab\run' 2>&1 | Out-Null
& $vmrun -T ws @g createDirectoryInGuest $vmx 'C:\lab\run' 2>&1 | Out-Null

# 3. Adapter inventory.
GuestCmd 'powershell -NoProfile -Command "Get-CimInstance Win32_VideoController | Select Name,PNPDeviceID,DriverVersion,Status,VideoModeDescription | ConvertTo-Json" > C:\lab\run\video.json 2>&1' | Out-Null
GuestCmd 'start "" /wait C:\Windows\System32\dxdiag.exe /x C:\lab\run\dxdiag.xml' | Out-Null
Pull 'video.json'; Pull 'dxdiag.xml'; Log 'collected video.json + dxdiag.xml'

# 4. D3D11 executables from the project build (stdout is one JSON object; exit code recorded).
foreach ($exe in 'd3d11-probe.exe','d3d11-present.exe') {
  & $vmrun -T ws @g CopyFileFromHostToGuest $vmx (Join-Path $GuestBuild $exe) "C:\lab\run\$exe" 2>&1 | Out-Null
}
$cases = [ordered]@{
  'probe-list' = 'd3d11-probe.exe --list-adapters --environment vm'
  'probe-vm'   = "d3d11-probe.exe --environment vm --vendor $Vendor"
}
if (-not $SkipPresent) { $cases['present-vm'] = "d3d11-present.exe --vendor $Vendor --width 960 --height 540" }
foreach ($k in $cases.Keys) {
  Log "guest: $($cases[$k])"
  $sw = [Diagnostics.Stopwatch]::StartNew()
  GuestCmd "cd /d C:\lab\run & $($cases[$k]) > C:\lab\run\$k.json 2> C:\lab\run\$k.stderr.txt & echo !ERRORLEVEL! > C:\lab\run\$k.exit.txt" | Out-Null
  Pull "$k.json"; Pull "$k.stderr.txt"; Pull "$k.exit.txt"
  $rc = (Get-Content (Join-Path $out "$k.exit.txt") -ErrorAction SilentlyContinue) -join ''
  Log "  -> exit $($rc.Trim()) after $([int]$sw.Elapsed.TotalSeconds)s"
}

# 5. Host-side evidence: mksSandbox.log only if (re)written during this boot.
& $vmrun -T ws @g captureScreen $vmx (Join-Path $out 'screen.png') 2>&1 | Out-Null
Copy-Item (Join-Path $lab 'vmware.log') $out
$mks = Get-Item (Join-Path $lab 'mksSandbox.log') -ErrorAction SilentlyContinue
if ($mks -and $mks.LastWriteTime -gt $bootTime) { Copy-Item $mks.FullName $out; Log 'mksSandbox.log updated this boot' }
else { Log 'mksSandbox.log NOT written this boot (no host 3D renderer started)' }
Log "results in $out"
$out
