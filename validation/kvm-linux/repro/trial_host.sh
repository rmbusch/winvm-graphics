#!/bin/sh
# Run one bounded GPU trial as an ordinary user of the local LXD lab.
# Usage: trial_host.sh NAME lab|cli [MAX_SECONDS]
set -eu
scripts=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
. "$scripts/host_gpu_common.sh"

usage() {
    echo "usage: trial_host.sh NAME lab|cli [MAX_SECONDS]" >&2
    exit 2
}

name=${1:-}
mode=${2:-}
max=${3:-900}
hostmem=${HOSTMEM:-4}
render=${RENDER_NODE:-/dev/dri/renderD128}
case $name in ''|base|install|stage|[!a-z0-9]*|*[!a-z0-9-]*) usage ;; esac
case $mode in lab|cli) ;; *) usage ;; esac
[ "$#" -le 3 ] && [ "${#name}" -le 40 ] && positive_integer "$max" 86400 || usage
if [ "$mode" = cli ]; then
    positive_integer "$hostmem" 64 && [ "$((hostmem & (hostmem - 1)))" -eq 0 ] || usage
fi

ct=local:wvg-venus-lab
device=wvg-render
umask 077
root="$HOME/.cache/wvg-venus"
mkdir -p -- "$root"
exec 9>>"$root/trial.lock"
flock -n 9 || { echo "another host trial is active" >&2; exit 2; }
dir="$root/$name"
mkdir -- "$dir"
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*" | tee -a "$dir/host.log"; }

lx() {
    limit=$1
    shift
    timeout -k 2 "$limit" lxc --project default "$@"
}

abort() {
    log "ABORT: $*"
    exit 3
}

guard() {
    free=$(vram_free) || abort "VRAM telemetry unavailable for $render"
    [ "$free" -ge 33554432 ] || abort "VRAM headroom below 32 MiB ($free)"
}

uptime_seconds() {
    read -r uptime unused < /proc/uptime || return 1
    printf '%s\n' "${uptime%%.*}"
}

select_gpu "$render" || abort "$render is not a readable amdgpu render node"
marker=$(lx 10 config get "$ct" user.wvg-venus-lab)
[ "$marker" = true ] || abort "container $ct is missing its dedicated lab marker"
config=$(lx 10 config show "$ct" --expanded)
if printf '%s\n' "$config" | grep -q "^  $device:"; then
    abort "container $ct already has a $device device"
fi
# Check for a preexisting render node, even one added under a different device name.
lx 10 exec "$ct" -- sh -c 'for node in /dev/dri/renderD*; do [ ! -e "$node" ] || exit 1; done' ||
    abort "container $ct must be running without a render node"

busy_max=0
for i in 1 2 3 4 5 6 7 8 9 10; do
    busy=$(gpu_counter gpu_busy_percent) || abort "GPU busy telemetry unavailable"
    free=$(vram_free) || abort "VRAM telemetry unavailable"
    [ "$busy" -le 15 ] && [ "$free" -ge 134217728 ] ||
        abort "precheck busy=$busy% free_vram=$free bytes (limits 15% and 128 MiB)"
    if [ "$busy" -gt "$busy_max" ]; then busy_max=$busy; fi
    sleep 1
done
free=$(vram_free) || abort "VRAM telemetry unavailable"
[ "$free" -ge 134217728 ] || abort "VRAM headroom fell below 128 MiB before attachment ($free)"
log "precheck render=$render PCI=$pci busy_max_10s=$busy_max free_vram=$free"

attach_attempted=
job=
sampler=
sample=
cleanup() {
    rc=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [ "$rc" -ne 0 ] && [ -n "$attach_attempted" ]; then
        # Stop only the dedicated lab, including any startup/preflight or renderer still running.
        lx 20 stop "$ct" --force >>"$dir/host.log" 2>&1 ||
            log "failed to stop $ct; check its state"
    fi
    for pid in "$job" "$sample" "$sampler"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    if [ -n "$attach_attempted" ]; then
        if lx 15 config device remove "$ct" "$device" >>"$dir/host.log" 2>&1; then
            log "render node removed from container"
        else
            log "failed to remove $device from $ct; check its configuration"
            if [ "$rc" -eq 0 ]; then rc=2; fi
        fi
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

wait_guarded() {
    while kill -0 "$job" 2>/dev/null; do
        guard
        sleep 1
    done
    guard
    rc=0
    wait "$job" || rc=$?
    job=
    return "$rc"
}

attach_attempted=1
timeout -k 2 15 lxc --project default config device add "$ct" "$device" unix-char \
    "source=$render" "path=$render" mode=0660 gid=0 >>"$dir/host.log" 2>&1 </dev/null &
job=$!
wait_guarded || { rc=$?; log "render node attach exit=$rc"; exit "$rc"; }
log "render node attached"

sh "$scripts/host_gpu_sample.sh" "$((max + 120))" 1 "$render" >"$dir/host-gpu.csv" 2>"$dir/host-gpu.log" &
sampler=$!
timeout -k 2 25 lxc --project default exec "$ct" -- sh -ec '
    actual=$(stat -Lc "%t:%T" "$1") || exit 3
    [ "$actual" = "$2" ] || { echo "attached render node has unexpected device number: $actual" >&2; exit 3; }
    exec vulkaninfo --summary
' sh "$render" "$render_devno" >"$dir/vulkaninfo.txt" 2>&1 </dev/null &
job=$!
wait_guarded || { rc=$?; log "vulkaninfo exit=$rc"; exit "$rc"; }

if [ "$mode" = lab ]; then
    set -- python3 /lab/src/lab.py phase "$name" --script trial.ps1 --gpu --overlay \
        --render-node "$render" --timeout "$max" --shot-every 20
else
    set -- /lab/src/cli_trial.sh "$name" "$max" "$hostmem" "$render"
fi
start=$(uptime_seconds)
deadline=$((start + max + 30))
next_sample=$start
sample_count=0
timeout -k 2 "$((max + 32))" lxc --project default exec "$ct" -- "$@" >"$dir/launcher.log" 2>&1 </dev/null &
job=$!

finish_sample() {
    rc=0
    wait "$sample" || rc=$?
    sample=
    case $rc in
        0)
            cat "$dir/sample.tmp" >>"$dir/engine-samples.jsonl"
            sample_count=$((sample_count + 1))
            ;;
        3)
            abort "sample PCI device does not match $render ($pci)"
            ;;
        4) ;;
        *)
            log "engine sample exit=$rc"
            exit "$rc"
            ;;
    esac
}

while :; do
    guard
    now=$(uptime_seconds)
    [ "$now" -lt "$deadline" ] || abort "host deadline"
    kill -0 "$sampler" 2>/dev/null || { log "host GPU sampler stopped"; exit 2; }
    if [ -n "$sample" ] && ! kill -0 "$sample" 2>/dev/null; then
        finish_sample
    fi
    if ! kill -0 "$job" 2>/dev/null; then
        break
    fi
    if [ -z "$sample" ] && [ "$now" -ge "$next_sample" ]; then
        timeout -k 2 14 lxc --project default exec "$ct" -- python3 /lab/src/lab.py sample "$name" "$pci" \
            >"$dir/sample.tmp" 2>>"$dir/sample.log" </dev/null &
        sample=$!
        next_sample=$((now + 10))
    fi
    sleep 1
done
rc=0
wait "$job" || rc=$?
job=
log "launcher exit=$rc"
[ "$rc" -eq 0 ] || exit "$rc"
if [ -n "$sample" ]; then
    while kill -0 "$sample" 2>/dev/null; do
        guard
        [ "$(uptime_seconds)" -lt "$deadline" ] || abort "host deadline"
        sleep 1
    done
    finish_sample
fi
guard
log "trial wall_s=$(( $(uptime_seconds) - start )) free_vram_end=$free matched_samples=$sample_count"
[ "$sample_count" -gt 0 ] || abort "no engine sample could be attributed to $render ($pci)"
