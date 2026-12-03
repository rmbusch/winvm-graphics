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

$targets = @(
    @{ Source = 'FormatTest.cs';       Output = 'd3d11-format-test.exe' }
    @{ Source = 'LargeSurfaceTest.cs'; Output = 'd3d11-large-surface.exe' }
)

foreach ($target in $targets) {
    $exe = Join-Path $build $target.Output
    $src = Join-Path $PSScriptRoot $target.Source
    $arguments = @(
        '/nologo', '/optimize+', '/platform:x64', '/target:exe'
        "/out:$exe"
        $src
    )
    & $compiler @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "csc.exe failed for $($target.Source) with exit code $LASTEXITCODE."
    }
    Write-Output $exe
}
