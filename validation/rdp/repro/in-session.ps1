# Runs inside the logged-on user's interactive session (launched by a /IT scheduled task).
# Records which Windows session this process is in, then runs the D3D11 probe and present benchmark.
param(
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$')][string]$Tag = 'run',
    [ValidatePattern('^(0[xX][0-9A-Fa-f]{1,4}|[0-9]{1,5})$')][string]$Vendor = '0x15ad',
    [switch]$SkipPresent, [ValidateRange(2,600)][int]$Frames = 300,
    [ValidateRange(3,30)][int]$Samples = 7, [ValidateRange(1,20)][int]$Warmup = 3
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$dir = Join-Path $PSScriptRoot $Tag
New-Item -ItemType Directory -Path $dir | Out-Null
Add-Type -Namespace W -Name U -MemberDefinition @'
[DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);
[DllImport("kernel32.dll")] public static extern uint WTSGetActiveConsoleSessionId();
[DllImport("kernel32.dll")] public static extern bool ProcessIdToSessionId(uint pid, out uint sid);
'@
$p = [Diagnostics.Process]::GetCurrentProcess()
$sid = 0; [void][W.U]::ProcessIdToSessionId([uint32]$p.Id, [ref]$sid)
$ts = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services'
$pol = Get-ItemProperty $ts -ErrorAction SilentlyContinue
$info = [ordered]@{
  tag = $Tag
  time_utc = (Get-Date).ToUniversalTime().ToString('o')
  user = "$env:USERNAME"
  env_SESSIONNAME = "$env:SESSIONNAME"
  process_session_id = $sid
  active_console_session_id = [W.U]::WTSGetActiveConsoleSessionId()
  sm_remotesession = [W.U]::GetSystemMetrics(0x1000)
  qwinsta = (& qwinsta.exe 2>&1 | Out-String)
  policy_bEnumerateHWBeforeSW = $pol.bEnumerateHWBeforeSW
  policy_AVC444ModePreferred = $pol.AVC444ModePreferred
  policy_AVCHardwareEncodePreferred = $pol.AVCHardwareEncodePreferred
  nla_UserAuthentication = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp').UserAuthentication
  screen = [Windows.Forms.Screen]::PrimaryScreen.Bounds.ToString()
}
$info | ConvertTo-Json | Set-Content "$dir\session.json"
Get-CimInstance Win32_VideoController | Select Name,PNPDeviceID,DriverVersion,Status,CurrentHorizontalResolution,CurrentVerticalResolution |
  ConvertTo-Json | Set-Content "$dir\video.json"

function Run($name, $exe, $argList) {
  $o = Start-Process -FilePath (Join-Path $PSScriptRoot $exe) -ArgumentList $argList -NoNewWindow -Wait -PassThru `
       -RedirectStandardOutput "$dir\$name.json" -RedirectStandardError "$dir\$name.stderr.txt"
  "$($o.ExitCode)" | Set-Content "$dir\$name.exit.txt"
  return $o.ExitCode
}
$listed = Run 'probe-list' 'd3d11-probe.exe' '--list-adapters --environment vm'
$rendered = Run 'probe-vm' 'd3d11-probe.exe' "--environment vm --vendor $Vendor --samples $Samples --warmup $Warmup"
if (-not $SkipPresent) {
  $sw = [Windows.Forms.Screen]::PrimaryScreen.WorkingArea
  $w = [Math]::Min(960, $sw.Width - 40); $h = [Math]::Min(540, $sw.Height - 40)
  $presented = Run 'present-vm' 'd3d11-present.exe' "--vendor $Vendor --width $w --height $h --frames $Frames"
  Write-Output "Presentation exit code $presented. See present-vm.json for pacing and display coverage."
}
'done' | Set-Content "$dir\done.txt"
if ($listed -ne 0) { exit $listed }
exit $rendered
