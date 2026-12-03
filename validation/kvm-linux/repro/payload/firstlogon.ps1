# Configure test signing and the logon agent inside the disposable guest.
$ErrorActionPreference = 'Stop'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = 'C:\wvg'
$out = "$root\out\install"
New-Item -ItemType Directory -Force "$root\logs", $out | Out-Null
Start-Transcript -Path "$root\logs\firstlogon.log" -Force | Out-Null

function Invoke-SetupCommand([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command exited with $LASTEXITCODE" }
}

try {
    Copy-Item -Force "$src\agent.ps1" "$root\agent.ps1"
    Invoke-SetupCommand bcdedit @('/set', '{current}', 'testsigning', 'on')
    Invoke-SetupCommand powercfg @('/hibernate', 'off')
    Invoke-SetupCommand powercfg @('/change', 'standby-timeout-ac', '0')
    Invoke-SetupCommand powercfg @('/change', 'monitor-timeout-ac', '0')
    Invoke-SetupCommand reg @('add', 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power',
        '/v', 'HiberbootEnabled', '/t', 'REG_DWORD', '/d', '0', '/f')

    foreach ($store in 'Root', 'TrustedPublisher') {
        Invoke-SetupCommand certutil @('-addstore', '-f', $store, "$src\VirtIOTestCert.cer")
    }

    $winlogon = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
    Set-ItemProperty $winlogon -Name AutoAdminLogon -Value '1'
    Remove-ItemProperty $winlogon -Name AutoLogonCount -ErrorAction SilentlyContinue
    Invoke-SetupCommand schtasks @('/create', '/f', '/tn', 'wvg-agent', '/sc', 'onlogon',
        '/ru', "$env:COMPUTERNAME\wvglab", '/it', '/rl', 'highest', '/tr',
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\wvg\agent.ps1')

    Get-CimInstance Win32_OperatingSystem | Format-List Caption, Version, BuildNumber, OSArchitecture |
        Out-File -Encoding utf8 "$out\os.txt"
    Invoke-SetupCommand bcdedit @('/enum', '{current}') | Out-File -Encoding utf8 "$out\bcdedit.txt"
    Invoke-SetupCommand schtasks @('/query', '/tn', 'wvg-agent', '/v', '/fo', 'list') |
        Out-File -Encoding utf8 "$out\task.txt"
    'ok' | Out-File -Encoding ascii "$out\done.flag"
} catch {
    $_ | Out-String | Out-File -Encoding utf8 "$out\failed.flag"
    throw
} finally {
    Stop-Transcript | Out-Null
    shutdown /s /t 10 /f
}
