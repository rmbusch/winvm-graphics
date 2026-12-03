[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('native', 'vm')]
    [string] $RunEnvironment,

    [string] $Vendor
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$exe = & (Join-Path $PSScriptRoot 'build.ps1')
$runArgs = @('--environment', $RunEnvironment.ToLowerInvariant())

function Invoke-Probe {
    param([string[]] $ProbeArguments, [int] $ExpectedExit)

    $lines = @(& $exe @ProbeArguments)
    $actualExit = $LASTEXITCODE
    if ($actualExit -ne $ExpectedExit -or $lines.Count -ne 1) {
        throw "Expected exit $ExpectedExit and one JSON line. Got exit $actualExit and output $lines"
    }
    $data = $lines[0] | ConvertFrom-Json
    if ($data.exit_code -ne $ExpectedExit) {
        throw 'JSON exit code differs from the process exit code.'
    }
    @{ Data = $data; Raw = $lines[0] }
}

$adapterList = (Invoke-Probe -ProbeArguments ($runArgs + '--list-adapters') -ExpectedExit 0).Data
if ($adapterList.mode -ne 'list_adapters' -or @($adapterList.adapters).Count -lt 1) {
    throw 'Adapter enumeration failed.'
}
if (@($adapterList.adapters | Where-Object { $_.software -and $_.selection -ne 'software_rejected' }).Count) {
    throw 'The adapter list allowed an adapter marked as software.'
}
$missing = (Invoke-Probe -ProbeArguments ($runArgs + @('--vendor', '0xFFFF')) -ExpectedExit 3).Data
if ($missing.error.operation -ne 'adapter_selection' -or $missing.adapter) {
    throw 'A request for an absent vendor did not fail adapter selection.'
}
$badArgument = (Invoke-Probe -ProbeArguments @('--samples', '2') -ExpectedExit 2).Data
if ($badArgument.error.operation -ne 'arguments') {
    throw 'Invalid sample count was not rejected as an argument error.'
}

if ($Vendor) { $runArgs += @('--vendor', $Vendor) }
$run = Invoke-Probe -ProbeArguments $runArgs -ExpectedExit 0
$data = $run.Data
if ($data.status -ne 'pass' -or $data.process_architecture -ne 'x64' -or $data.environment -ne $RunEnvironment -or
    $null -eq $data.adapter -or $data.adapter.software -or @($data.workloads).Count -ne 3) {
    throw 'The hardware render did not return three passing workloads.'
}
if ($Vendor -and $data.expected_vendor_id -ne $data.adapter.vendor_id) {
    throw 'The selected adapter has the wrong vendor.'
}

$candidates = @($data.adapters | Where-Object { $_.selection -eq 'selected' })
if ($candidates.Count -ne 1 -or $candidates[0].luid -ne $data.adapter.luid) {
    throw 'The D3D11 adapter identity differs from the selected DXGI adapter.'
}

$gpuTimes = @($data.workloads | ForEach-Object { $_.samples } | Select-Object -ExpandProperty gpu_batch_ms -Unique)
$constant = $gpuTimes.Count -eq 1
$expectedObservation = if ($constant) { 'constant_across_all_workloads' } else { 'varying' }
if ($data.gpu_timing_observation -ne $expectedObservation) {
    throw 'Timestamp classification does not match the measured batches.'
}
foreach ($workload in $data.workloads) {
    if (($null -eq $workload.median_gpu_million_pixels_per_second) -ne $constant) {
        throw "Unexpected GPU throughput for $($workload.name)."
    }
    if ($workload.full_verification.pixels_checked -ne $workload.width * $workload.height -or
        $workload.full_verification.mismatches -ne 0 -or
        @($workload.warmup).Count -ne $data.warmup_batches_per_workload -or
        @($workload.samples).Count -ne $data.requested_samples_per_workload) {
        throw "Incomplete verification or measurement for $($workload.name)."
    }
    foreach ($sample in $workload.samples) {
        if ($sample.gpu_timestamp_ticks -le 0 -or $sample.gpu_timestamp_frequency_hz -le 0 -or
            $sample.gpu_batch_ms -le 0 -or $sample.cpu_observed_batch_ms -le 0 -or
            $sample.verification.pixels_checked -ne 109 -or $sample.verification.mismatches -ne 0) {
            throw "Invalid sample for $($workload.name)."
        }
    }
}

$report = Join-Path $PSScriptRoot ('build/' + $data.environment + '.json')
[IO.File]::WriteAllText($report, $run.Raw + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
Write-Output "Passed on $($data.machine) with $($data.adapter.description). Report saved to $report"
