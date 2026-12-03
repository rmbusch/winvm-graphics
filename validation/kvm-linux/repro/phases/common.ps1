# Shared helpers dot-sourced by phase scripts.
function Save-Output([string]$Name, [scriptblock]$Block) {
    try { & $Block 2>&1 | Out-String -Width 400 | Out-File -Encoding utf8 (Join-Path $Out $Name) }
    catch { $_ | Out-String | Out-File -Encoding utf8 (Join-Path $Out $Name) }
}

function Invoke-Probe([string]$Name, [string[]]$Arguments, [int]$TimeoutSeconds = 600, [string]$Tool = 'd3d11-probe.exe') {
    $exe = "C:\wvg\bin\$Tool"
    $json = Join-Path $Out "$Name.json"
    $err = Join-Path $Out "$Name.stderr.txt"
    $start = Get-Date
    $p = Start-Process -FilePath $exe -ArgumentList $Arguments -NoNewWindow -PassThru `
        -RedirectStandardOutput $json -RedirectStandardError $err
    $null = $p.Handle
    if (-not $p.WaitForExit($TimeoutSeconds * 1000)) {
        if (-not $p.HasExited) { $p.Kill() }
        $null = $p.WaitForExit(5000)
        $code = 'timeout'
    } else { $code = $p.ExitCode }
    $elapsed = [math]::Round(((Get-Date) - $start).TotalSeconds, 1)
    "$code" | Out-File -Encoding ascii (Join-Path $Out "$Name.exit")
    "probe $Name args=[$($Arguments -join ' ')] exit=$code elapsed_s=$elapsed"
}

function Assert-ProbeExit([string]$Name, [int]$Expected) {
    $code = (Get-Content -LiteralPath (Join-Path $Out "$Name.exit") -TotalCount 1).Trim()
    if ($code -ne [string]$Expected) { throw "probe $Name exited with $code, expected $Expected" }
}

function Save-DisplayState([string]$Suffix) {
    Save-Output "display-$Suffix.txt" {
        Get-PnpDevice -Class Display | ForEach-Object {
            $id = $_.InstanceId
            [pscustomobject]@{
                FriendlyName = $_.FriendlyName; InstanceId = $id; Status = $_.Status; Present = $_.Present
                ProblemCode = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_ProblemCode -ErrorAction SilentlyContinue).Data
                Service = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_Service -ErrorAction SilentlyContinue).Data
                DriverVersion = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_DriverVersion -ErrorAction SilentlyContinue).Data
                DriverInf = (Get-PnpDeviceProperty -InstanceId $id -KeyName DEVPKEY_Device_DriverInfPath -ErrorAction SilentlyContinue).Data
            }
        } | Format-List
    }
    Save-Output "videocontroller-$Suffix.txt" {
        Get-CimInstance Win32_VideoController | Format-List Name, PNPDeviceID, DriverVersion, Status, ConfigManagerErrorCode, AdapterCompatibility
    }
}

New-Item -ItemType Directory -Force 'C:\wvg\bin' | Out-Null
foreach ($tool in 'd3d11-probe.exe', 'd3d11-present.exe') {
    $from = Join-Path $Payload "wvg\$tool"
    Copy-Item -Force -LiteralPath $from -Destination "C:\wvg\bin\$tool"
}
