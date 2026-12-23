# Common Linux AM build and XiangShan DiffTest entry points.
XS_SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

xs_find_runtime() {
    local home ref
    EMU=
    for home in "${XIANG_SHAN_HOME:-}" "${NOOP_HOME:-}" "${SHAN:-}" \
                "$HOME/xs-env/XiangShan" "$HOME/XiangShan" "$HOME/xiangshan" "$HOME/Desktop/XiangShan"; do
        [[ -n "$home" ]] || continue
        if [[ -x "$home/build/emu_t4" || -x "$home/build/emu" ]]; then
            EMU="$home/build/emu"
            if [[ -x "$home/build/emu_t4" ]]; then
                EMU_T4=${EMU_T4:-$home/build/emu_t4}
            fi
            break
        fi
    done
    if [[ -n "${EMU_T4:-}" ]]; then EMU="$EMU_T4"; fi
    [[ -n "$EMU" && -x "$EMU" ]] || { echo "Missing XiangShan emulator: $EMU" >&2; return 1; }
    if [[ -z "${NEMU_SO:-}" ]]; then
        for ref in "${NEMU_HOME:-$HOME/xs-env/NEMU}/build/riscv64-nemu-interpreter-so" \
                   "$home/build/riscv64-nemu-interpreter-so" \
                   "$home/ready-to-run/riscv64-nemu-interpreter-so"; do
            if [[ -f "$ref" ]]; then NEMU_SO=$ref; break; fi
        done
    fi
    [[ -f "${NEMU_SO:-}" ]] || { echo "Missing NEMU_SO" >&2; return 1; }
    export EMU_T4 NEMU_SO
}

# A C entry point can start with a compiler-generated read of vlenb, even
# when its first statement enables VS. Check the actual entry sequence.
xs_check_vector_entry() (
    set -o pipefail
    riscv64-unknown-elf-objdump --no-show-raw-insn --disassemble=main "$1" |
        awk '
        /<main>:/ { in_main = 1; next }
        in_main && !enabled && $1 ~ /^[[:xdigit:]]+:$/ {
            if ($2 == "csrs" && $3 ~ /^mstatus,/) enabled = 1
            else if ($2 ~ /^v/ || ($2 ~ /^csr/ && $0 ~ /[,[:space:]]v(lenb|l|type|start|csr|xsat|xrm)([,[:space:]]|$)/)) {
                print "Vector access before mstatus.VS in main:", $0 > "/dev/stderr"
                bad = 1
            }
        }
        END {
            if (!enabled) print "Missing csrs mstatus in main" > "/dev/stderr"
            exit (!enabled || bad)
        }'
)

# Different source trees still share nexus-am's archives. Serialize clean and build.
xs_build() (
    local dir=$1 makefile=$2
    shift 2
    exec 9<"${AM_HOME:?Set AM_HOME to nexus-am}" || exit 1
    flock -x 9 || exit 1
    if [[ "${XS_MODEL_IMAGE:-0}" == 1 ]]; then
        python3 "$dir/oracle.py" "$dir/model_data.inc" || exit 1
    fi
    make -C "$dir" -f "$makefile" clean || exit 1
    make -C "$dir" -f "$makefile" ARCH=riscv64-xs CROSS_COMPILE=riscv64-unknown-elf- \
        MARCH=rv64gcv CC="riscv64-unknown-elf-gcc -ffreestanding" "$@" || exit 1
    local images=("$dir"/build/*-riscv64-xs.bin)
    if [[ ${#images[@]} -ne 1 || ! -s "${images[0]}" ]]; then
        echo "Expected one riscv64-xs image in $dir/build" >&2
        exit 1
    fi
    xs_check_vector_entry "${images[0]%.bin}.elf" || exit 1
    if [[ -n "${XS_IMAGE_OUT:-}" ]]; then
        cp "${images[0]}" "$XS_IMAGE_OUT"
    fi
)

# The caller snapshots the image under the build lock.
xs_difftest() {
    local name=$1 image=$2 log=$3 work rc=0
    : > "$log" || return 1
    if [[ -n "${EMU_T4:-}" ]]; then
        work=$(dirname "$image")
        python3 "$XS_SCRIPTS/sim_batch.py" "$work/batch" "$name=$image" || rc=$?
        if [[ -f "$work/batch/$name.log" ]]; then
            cp "$work/batch/$name.log" "$log" || return 1
        else
            echo "Missing simulation log in $work/batch" >&2
            return 1
        fi
        return "$rc"
    fi
    "$EMU" -i "$image" --diff "$NEMU_SO" --ram-size=256MB --no-snapshot > "$log" 2>&1 || return $?
    grep -q 'Difftest enabled' "$log" && grep -q 'HIT GOOD TRAP' "$log" &&
        ! grep -Eq 'HIT BAD TRAP|HIT GOOD TRAP at pc *= *0x0*[eE]\b|ABORT|different at pc|_FAIL\b' "$log"
}


# Keep one run's image and logs independent of any later clean or rebuild.
xs_run_suite() {
    local name=$1 src=$2 prefix=$3 work=$4 rc=0
    XS_IMAGE_OUT="$work/$name.bin" xs_build "$src" Makefile > "$work/build.log" 2>&1 || {
        cp "$work/build.log" "${prefix}_BUILD.log"
        tail -30 "$work/build.log" >&2
        return 1
    }
    cp "$work/build.log" "${prefix}_BUILD.log" || return 1
    xs_difftest "$name" "$work/$name.bin" "$work/${name}_run.log" || rc=$?
    cp "$work/${name}_run.log" "${prefix}_RUN.log" || return 1
    if ((rc == 0)); then
        python3 "$XS_SCRIPTS/check_finals.py" "$work/${name}_run.log" || return 1
    fi
    return "$rc"
}
