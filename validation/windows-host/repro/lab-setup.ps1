# winvm-graphics-lab first-logon setup: install VMware Tools (incl. SVGA WDDM driver), keep the session awake.
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force C:\lab | Out-Null
$log = 'C:\lab\setup.log'
function Log($m) { "$(Get-Date -Format o) $m" | Add-Content $log }
Log 'lab-setup start'

# Never sleep / blank / lock: the GPU tests need a live interactive desktop.
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
reg add 'HKCU\Control Panel\Desktop' /v ScreenSaveActive /t REG_SZ /d 0 /f | Out-Null
reg add 'HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization' /v NoLockScreen /t REG_DWORD /d 1 /f | Out-Null

$setup = $null
foreach ($d in 'D','E','F','G','H','I','J','K') {
  if (Test-Path "${d}:\setup64.exe") { $setup = "${d}:\setup64.exe"; break }
}
if (-not $setup) { Log 'ERROR: VMware Tools media (setup64.exe) not found'; exit 1 }
Log "Tools installer: $setup"
$p = Start-Process -FilePath $setup -ArgumentList '/S /v "/qn REBOOT=R ADDLOCAL=ALL /l*v C:\lab\vmtools-install.log"' -Wait -PassThru
Log "Tools installer exit: $($p.ExitCode)"

Get-CimInstance Win32_VideoController | Select-Object Name, PNPDeviceID, DriverVersion, DriverDate |
  Format-List | Out-File C:\lab\video-after-tools.txt
Log 'lab-setup done; rebooting'
'done' | Set-Content C:\lab\stage1.done
shutdown /r /t 10 /c "winvm-graphics-lab: VMware Tools installed"
