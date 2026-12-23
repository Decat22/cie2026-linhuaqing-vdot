#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
target=${1:-help}
shift || true
case "$target" in
  report) exec python3 scripts/parse_latency.py tests/results/STEP8A_LATENCY_RUN.log ;;
  cases) exec python3 scripts/gen_cases.py "${1:-256}" "${2:-20261127}" ;;
  verilator)
    cd docs/synthesis
    exec bash ./run_verilator.sh ;;
  formal)
    bash docs/synthesis/run_formal.sh
    bash scripts/run_formal_v2.sh "$@"
    exec bash scripts/run_formal_chisel_equiv.sh "$@" ;;
  iverilog)
    cd docs/synthesis
    work="$(mktemp -d)"
    trap '/bin/rm -rf "$work"' EXIT
    iverilog -g2012 -s tb_vdot_units -o "$work/tb1" \
      tb_vdot_units.v baseline_unit.v vdot_unit.v vdot_unit_pipe2.v \
      vdot_unit_csa_comb.v vdot_unit_csa_pipe2.v \
      vdot_acc_csa_comb.v vdot_acc_csa_pipe2.v
    vvp "$work/tb1"
    iverilog -g2012 -s tb_vdot_v2 -o "$work/tb2" tb_vdot_v2.v \
      vdot_acc_csa_pipe2_opt.v vdot16_acc_csa_pipe2_cut6.v vdot16_acc_csa_pipe2.v
    vvp "$work/tb2"
    exit 0 ;;
  synth)
    bash docs/synthesis/run_verilator.sh
    bash docs/synthesis/run_synth_lib.sh docs/synthesis/Nangate45_typ.lib "$@"
    python3 scripts/estimate_power.py --lib docs/synthesis/Nangate45_typ.lib --synth-dir "${SYNTH_OUT:-docs/synthesis}"
    if [[ " $* " == *" --fa-map "* ]]; then
        python3 scripts/estimate_power.py --lib docs/synthesis/Nangate45_typ.lib --synth-dir "${SYNTH_OUT:-docs/synthesis}" --fa-map
    fi
    exec bash scripts/run.sh formal ;;
  latency|random|gemv)
    export XIANG_SHAN_HOME="${XIANG_SHAN_HOME:-${NOOP_HOME:-}}"
    exec bash "tests/$target/run_$target.sh" "$@" ;;
  hello|vadd|vdot) app=sw/$target ;;
  baseline|counter|benchmark|illegal_e16|exceptions_and_spec|tiny_llm) app=tests/$target ;;
  *) echo '用法：bash scripts/run.sh {report|cases|synth|verilator|formal|iverilog|latency|random|gemv|hello|vadd|vdot|baseline|counter|benchmark|illegal_e16|exceptions_and_spec|tiny_llm}'
     [[ "$target" == help ]] && exit 0
     exit 2 ;;
esac
: "${AM_HOME:?请先加载 xs-env 环境}"
source scripts/xs_runtime.sh
if [[ "$app" == tests/tiny_llm ]]; then
    XS_MODEL_IMAGE=1
    set -- MODEL_IMAGE=1 RVV_QK=1 RMS_SUM_PAIR=1 USE_VDOT16=1 "$@"
fi
xs_build "$app" Makefile "$@"
