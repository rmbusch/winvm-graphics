#!/bin/sh
# Read-only amdgpu sysfs sampler for the selected render node.
# Usage: host_gpu_sample.sh SECONDS [INTERVAL [RENDER_NODE]] > samples.csv
set -eu
scripts=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
. "$scripts/host_gpu_common.sh"
duration=${1:-}
interval=${2:-1}
render=${3:-/dev/dri/renderD128}
if [ "$#" -gt 3 ] || ! positive_integer "$duration" 86520 || ! positive_integer "$interval" 60; then
    echo "usage: host_gpu_sample.sh SECONDS [INTERVAL [RENDER_NODE]]" >&2
    exit 2
fi
select_gpu "$render" || { echo "cannot read amdgpu counters for $render" >&2; exit 1; }

hw=
for candidate in "$gpu_dev"/hwmon/hwmon*; do
    if [ -d "$candidate" ]; then hw=$candidate; break; fi
done
echo "unix_ms,gpu_busy_percent,vram_used_bytes,gtt_used_bytes,power_uw,sclk_hz"
end=$(( $(date +%s) + duration ))
while [ "$(date +%s)" -lt "$end" ]; do
    busy=$(gpu_counter gpu_busy_percent)
    vram=$(gpu_counter mem_info_vram_used)
    gtt=$(gpu_counter mem_info_gtt_used)
    power=
    sclk=
    if [ -n "$hw" ]; then
        power=$(cat "$hw/power1_average" 2>/dev/null || cat "$hw/power1_input" 2>/dev/null || true)
        sclk=$(cat "$hw/freq1_input" 2>/dev/null || true)
    fi
    printf '%s,%s,%s,%s,%s,%s\n' "$(date +%s%3N)" "$busy" "$vram" "$gtt" "$power" "$sclk"
    sleep "$interval"
done
