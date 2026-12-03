[CmdletBinding()]
param([string]$OutputDirectory)

$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) {
    throw 'The x64 .NET Framework 4.x compiler was not found. Use Windows x64 with .NET Framework 4.8 or later.'
}

$build = if ($OutputDirectory) { $OutputDirectory } else { Join-Path $PSScriptRoot 'build' }
$null = New-Item -ItemType Directory -Path $build -Force
$exe = Join-Path $build 'd3d11-probe.exe'
$shader = Join-Path $PSScriptRoot 'Probe.hlsl'
$arguments = @(
    '/nologo', '/warnaserror+', '/optimize+', '/unsafe+', '/platform:x64', '/target:exe'
    "/out:$exe"
    "/reference:$(Join-Path $framework 'System.Web.Extensions.dll')"
    "/resource:$shader,Probe.hlsl"
    (Join-Path $PSScriptRoot 'D3D11.cs')
    (Join-Path $PSScriptRoot 'Probe.cs')
)
& $compiler @arguments
if ($LASTEXITCODE -ne 0) {
    throw "csc.exe exited with code $LASTEXITCODE."
}
Write-Output $exe
