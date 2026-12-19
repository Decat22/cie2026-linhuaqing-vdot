#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
target=${1:-help}
shift || true
case "$target" in
  report) exec python3 scripts/parse_latency.py tests/results/STEP8A_LATENCY_RUN.log ;;
  cases) exec python3 scripts/gen_cases.py "${1:-256}" "${2:-20261127}" ;;
  latency|random|gemv)
    export XIANG_SHAN_HOME="${XIANG_SHAN_HOME:-${NOOP_HOME:-}}"
    exec bash "tests/$target/run_$target.sh" "$@" ;;
  hello|vadd|vdot) app=sw/$target ;;
  baseline|counter|benchmark|illegal_e16) app=tests/$target ;;
  *) echo '用法：bash scripts/run.sh {report|cases|latency|random|gemv|hello|vadd|vdot|baseline|counter|benchmark|illegal_e16}'
     [[ "$target" == help ]] && exit 0
     exit 2 ;;
esac
: "${AM_HOME:?请先加载 xs-env 环境}"
exec make -C "$app" ARCH=riscv64-xs LINUX_GNU_TOOLCHAIN=1 MARCH=rv64gcv "$@"
