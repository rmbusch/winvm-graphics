<#
.SYNOPSIS
    Install the official Microsoft WHQL VMware SVGA 3D WDDM driver in a Windows x64 guest.

.DESCRIPTION
    Installs the VMware SVGA 3D display driver (Win10\vm3d.inf) from either a local
    VMware Tools x64 installer executable (extracted via /a without installing the rest
    of VMware Tools) or a pre-extracted driver directory containing vm3d.inf.

    Optionally enables the Windows Remote Desktop hardware graphics adapter policy
    (bEnumerateHWBeforeSW = 1) so RDP sessions enumerate the hardware WDDM adapter
    before Microsoft Basic Render Driver.

.EXAMPLE
    .\install-vmware-svga3d.ps1 -InstallerPath C:\Users\Public\VMware-tools-13.1.5-25544008-x64.exe -EnableRdpHardwareGpu

.EXAMPLE
    .\install-vmware-svga3d.ps1 -DriverDir D:\video_wddm\Win10 -EnableRdpHardwareGpu -Restart
#>
[CmdletBinding()]
param(
    [string]$InstallerPath,
    [string]$DriverDir,
    [string]$ExpectedSha256,
    [switch]$EnableRdpHardwareGpu,
    [switch]$Restart
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($InstallerPath) -eq [string]::IsNullOrWhiteSpace($DriverDir)) {
    throw 'Specify exactly one of -InstallerPath (VMware Tools x64 .exe) or -DriverDir (folder containing vm3d.inf).'
}

$vmDevice = Get-PnpDevice -Class Display -PresentOnly | Where-Object { $_.InstanceId -match 'VEN_15AD' }
if (-not $vmDevice) {
    throw 'No VMware SVGA PCI display device (VEN_15AD) detected. Ensure the VM is booted with vmvga.'
}

$stageDir = $null
try {
    if ($InstallerPath) {
        if (-not (Test-Path -LiteralPath $InstallerPath -PathType Leaf)) {
            throw "Installer not found: $InstallerPath"
        }
        $sig = Get-AuthenticodeSignature -LiteralPath $InstallerPath
        if ($sig.Status -ne 'Valid') {
            throw "Authenticode signature check failed ($($sig.Status)) for $InstallerPath"
        }
        if ($ExpectedSha256) {
            $actualSha = (Get-FileHash -LiteralPath $InstallerPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actualSha -ne $ExpectedSha256.ToLowerInvariant()) {
                throw "SHA-256 mismatch: got $actualSha, expected $ExpectedSha256"
            }
        }
        $stageDir = Join-Path $env:TEMP ('vmware-svga-install-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
        $extractDir = Join-Path $stageDir 'extracted'
        New-Item -ItemType Directory -Path $extractDir -Force | Out-Null
        Write-Host "Extracting driver package from $InstallerPath ..."
        $proc = Start-Process -FilePath $InstallerPath `
            -ArgumentList @('/a', '/s', "/v`"/qn TARGETDIR=$extractDir`"") -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            throw "Installer administrative extraction (/a) exited with code $($proc.ExitCode)."
        }
        $infPath = Join-Path $extractDir 'VMware\VMware Tools\VMware\Drivers\video_wddm\Win10\vm3d.inf'
        if (-not (Test-Path -LiteralPath $infPath -PathType Leaf)) {
            $found = Get-ChildItem -Path $extractDir -Recurse -Filter 'vm3d.inf' |
                Where-Object { $_.DirectoryName -match 'Win10' } |
                Select-Object -First 1
            if (-not $found) {
                $found = Get-ChildItem -Path $extractDir -Recurse -Filter 'vm3d.inf' | Select-Object -First 1
            }
            if (-not $found) {
                throw "Could not locate vm3d.inf under extracted directory $extractDir"
            }
            $infPath = $found.FullName
        }
    } else {
        if (-not (Test-Path -LiteralPath $DriverDir -PathType Container)) {
            throw "Driver directory not found: $DriverDir"
        }
        $infPath = Join-Path $DriverDir 'vm3d.inf'
        if (-not (Test-Path -LiteralPath $infPath -PathType Leaf)) {
            throw "vm3d.inf not found in $DriverDir"
        }
    }

    Write-Host "Installing WHQL display driver: $infPath"
    Select-String -Path $infPath -Pattern '^\s*DriverVer\s*=' | ForEach-Object { Write-Host $_.Line.Trim() }
    & pnputil.exe /add-driver $infPath /install
    if ($LASTEXITCODE -notin 0, 259, 3010) {
        throw "pnputil exited with code $LASTEXITCODE."
    }

    if ($EnableRdpHardwareGpu) {
        $regPath = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services'
        New-Item -Path $regPath -Force | Out-Null
        New-ItemProperty -Path $regPath -Name 'bEnumerateHWBeforeSW' -Value 1 -PropertyType DWord -Force | Out-Null
        Write-Host 'Enabled RDP hardware GPU policy (bEnumerateHWBeforeSW = 1).'
    }

    & pnputil.exe /enum-devices /class Display /drivers
    if ($Restart) {
        Write-Host 'Restarting Windows...'
        Restart-Computer -Force
    } else {
        Write-Host 'Driver installation complete. Restart Windows to activate the updated WDDM driver.'
    }
} finally {
    if ($stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
