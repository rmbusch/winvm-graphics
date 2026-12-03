# Shared render-node validation and sysfs reads for the Linux host scripts.
LC_ALL=C
export LC_ALL

positive_integer() {
    case $1 in ''|0*|*[!0-9]*) return 1 ;; esac
    [ "${#1}" -le 6 ] && [ "$1" -le "$2" ]
}

gpu_counter() {
    IFS= read -r value < "$gpu_dev/$1" || return 1
    case $value in ''|0?*|*[!0-9]*) return 1 ;; esac
    [ "${#value}" -le 18 ] || return 1
    printf '%s\n' "$value"
}

select_gpu() {
    case $1 in /dev/dri/renderD*) number=${1#/dev/dri/renderD} ;; *) return 1 ;; esac
    case $number in ''|*[!0-9]*) return 1 ;; esac
    [ "${#number}" -le 6 ] && [ -c "$1" ] || return 1
    drm=/sys/class/drm/${1##*/}
    IFS=: read -r major minor < "$drm/dev" || return 1
    positive_integer "$major" 4095 && positive_integer "$minor" 1048575 || return 1
    expected=$(printf '%x:%x' "$major" "$minor") || return 1
    render_devno=$(stat -Lc '%t:%T' -- "$1") || return 1
    [ "$expected" = "$render_devno" ] || return 1
    gpu_dev=$(readlink -e "$drm/device") || return 1
    pci=${gpu_dev##*/}
    case $pci in
        [0-9a-f][0-9a-f][0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f].[0-7]) ;;
        *) return 1 ;;
    esac
    IFS= read -r vendor < "$gpu_dev/vendor" || return 1
    [ "$vendor" = 0x1002 ] || return 1
    [ -r "$gpu_dev/gpu_busy_percent" ] && [ -r "$gpu_dev/mem_info_vram_total" ] &&
        [ -r "$gpu_dev/mem_info_vram_used" ]
}

vram_free() {
    total=$(gpu_counter mem_info_vram_total) || return 1
    used=$(gpu_counter mem_info_vram_used) || return 1
    [ "$total" -gt 0 ] || return 1
    printf '%s\n' "$((total - used))"
}
