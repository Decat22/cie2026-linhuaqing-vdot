#!/usr/bin/env bash
# ============================================================
# CIE2026 — Verilator 1,000,000-Cycle Equivalence & Streaming Stress Test
# Verifies all 8 datapath variants:
#   1. baseline_unit       (serial ripple-CPA chain)
#   2. vdot_unit           (1-stage balanced CPA tree)
#   3. vdot_unit_csa_comb  (1-stage fused Baugh-Wooley + Dadda-CSA + 16b Sklansky)
#   4. vdot_unit_pipe2     (2-stage multiplier + CPA tree)
#   5. vdot_unit_csa_pipe2 (2-stage fused Baugh-Wooley + Dadda-CSA + 16b Sklansky)
#   6. vdot_acc_csa_comb   (1-stage fused vdot.vv + vdotacc.vv + 29b Sklansky)
#   7. vdot_acc_csa_pipe2  (2-stage fused vdot.vv + vdotacc.vv + 29b Sklansky)
#   8. vdot16_acc_csa_pipe2 (8/16 active lanes, optional accumulation)
# ============================================================
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

HERE="$(cd "$(dirname "$0")" && pwd)"
BUILD_DIR="$(mktemp -d "${TMPDIR:-/tmp}/vdot-verilator.XXXXXXXX")"
trap '/bin/rm -rf "$BUILD_DIR"' EXIT
# Keep generated Makefile paths independent of punctuation in the checkout.
cp "$HERE"/*.v "$BUILD_DIR/"
cd "$BUILD_DIR"

cat << 'EOF' > "$BUILD_DIR/sim_main.cpp"
#include "Vvdot_all_variants_top.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>

static int32_t golden_dot8(uint64_t a_lo, uint64_t b_lo) {
    int32_t sum = 0;
    for (int i = 0; i < 8; i++) {
        int8_t ai = static_cast<int8_t>((a_lo >> (8 * i)) & 0xffu);
        int8_t bi = static_cast<int8_t>((b_lo >> (8 * i)) & 0xffu);
        sum += static_cast<int32_t>(ai) * static_cast<int32_t>(bi);
    }
    return sum;
}

static uint64_t xorshift64(uint64_t &s) {
    s ^= s << 13;
    s ^= s >> 7;
    s ^= s << 17;
    return s;
}

static void set_w128(VlWide<4> &dst, uint64_t lo, uint64_t hi) {
    dst[0] = static_cast<uint32_t>(lo & 0xffffffffull);
    dst[1] = static_cast<uint32_t>(lo >> 32);
    dst[2] = static_cast<uint32_t>(hi & 0xffffffffull);
    dst[3] = static_cast<uint32_t>(hi >> 32);
}

static bool check_w128(const VlWide<4> &got, uint32_t exp32) {
    return got[0] == exp32 &&
           got[1] == 0u && got[2] == 0u && got[3] == 0u;
}

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    auto *top = new Vvdot_all_variants_top;

    // Reset sequence
    top->clk = 0;
    top->rst_n = 0;
    top->in_is_vdot = 0;
    top->in_is_vdotacc = 0;
    top->in_is_vdot16 = 0;
    set_w128(top->vs1, 0, 0);
    set_w128(top->vs2, 0, 0);
    set_w128(top->old_vd, 0, 0);
    for (int i = 0; i < 4; i++) {
        top->clk = !top->clk;
        top->eval();
    }
    top->rst_n = 1;

    uint64_t rng = 0x20261219cafebabeull;
    const int TOTAL_CYCLES = 1000000;

    bool s1_valid = false, out_ever_valid = false;
    uint32_t s1_exp_dot = 0, held_exp_dot = 0;
    uint32_t s1_exp_acc = 0, held_exp_acc = 0;
    uint32_t s1_unified = 0, held_unified = 0;
    uint64_t comb_checks = 0, pipe_checks = 0, hold_checks = 0;

    const uint64_t corners_a[8] = {
        0x0807060504030201ull, 0x0807060504030201ull,
        0x8080808080808080ull, 0x8080808080808080ull,
        0x7f7f7f7f7f7f7f7full, 0x807f00807f00807full,
        0x0000000000000000ull, 0xffffffffffffffffull
    };
    const uint64_t corners_b[8] = {
        0x0101010101010101ull, 0xffffffffffffffffull,
        0x8080808080808080ull, 0x7f7f7f7f7f7f7f7full,
        0x7f7f7f7f7f7f7f7full, 0x000080ffff7f0102ull,
        0xffffffffffffffffull, 0xffffffffffffffffull
    };
    const uint32_t corners_acc[8] = {
        0x00000000u, 0xffffffffu, 0x7fffffffu, 0x80000000u,
        0x7fffe000u, 0x80010000u, 0x12345678u, 0xdeadbeefu
    };

    for (int cyc = 0; cyc < TOTAL_CYCLES; cyc++) {
        uint64_t a_lo, b_lo, a_hi, b_hi, old_lo, old_hi;
        bool valid_in, is_acc, is16;

        if (cyc < 8) {
            a_lo = corners_a[cyc];
            b_lo = corners_b[cyc];
            a_hi = 0xdeadbeefcafebabeull ^ cyc;
            b_hi = 0x13579bdf2468ace0ull ^ cyc;
            old_lo = (0xfedcba98ull << 32) | corners_acc[cyc];
            old_hi = 0xa5a5a5a55a5a5a5aull ^ cyc;
            valid_in = true;
            is_acc = (cyc >= 2);
            is16 = (cyc & 1);
        } else {
            a_lo = xorshift64(rng);
            b_lo = xorshift64(rng);
            if ((cyc & 3) == 0) {
                for (int b = 0; b < 8; b++) {
                    uint8_t pick = (xorshift64(rng) & 3);
                    uint8_t val = (pick == 0) ? 0x80 : (pick == 1) ? 0x7f : (pick == 2) ? 0x00 : 0xff;
                    a_lo = (a_lo & ~(0xffull << (8 * b))) | (uint64_t(val) << (8 * b));
                }
            }
            a_hi = xorshift64(rng) | 1ull;
            b_hi = xorshift64(rng) | 1ull;
            old_lo = xorshift64(rng) | (1ull << 40);
            old_hi = xorshift64(rng) | 1ull;
            valid_in = ((xorshift64(rng) & 3ull) != 0ull);
            is_acc = ((xorshift64(rng) & 1ull) != 0ull);
            is16 = (xorshift64(rng) & 1ull);
        }

        // Drive inputs before rising edge
        top->clk = 0;
        top->in_is_vdot = valid_in ? 1 : 0;
        top->in_is_vdotacc = is_acc;
        top->in_is_vdot16 = is16;
        set_w128(top->vs1, a_lo, a_hi);
        set_w128(top->vs2, b_lo, b_hi);
        set_w128(top->old_vd, old_lo, old_hi);
        top->eval();

        uint32_t exp_dot = static_cast<uint32_t>(golden_dot8(a_lo, b_lo));
        uint32_t exp_acc = exp_dot + (is_acc ? static_cast<uint32_t>(old_lo & 0xffffffffull) : 0u);

        // Verify all 4 combinational variants immediately
        if (!check_w128(top->vd_base, exp_dot) ||
            !check_w128(top->vd_tree, exp_dot) ||
            !check_w128(top->vd_csa_comb, exp_dot) ||
            !check_w128(top->vd_acc_csa_comb, exp_acc)) {
            std::fprintf(stderr, "COMB MISMATCH at cyc=%d exp_dot=0x%08x exp_acc=0x%08x got_acc=0x%08x\n",
                         cyc, exp_dot, exp_acc, top->vd_acc_csa_comb[0]);
            std::exit(1);
        }
        comb_checks++;

        // Rising clock edge: Stage 1 -> Stage 2 output, Stage 0 -> Stage 1
        top->clk = 1;
        top->eval();

        if (s1_valid) {
            held_exp_dot = s1_exp_dot;
            held_exp_acc = s1_exp_acc;
            held_unified = s1_unified;
            out_ever_valid = true;
            if (!check_w128(top->vd_pipe2, held_exp_dot) ||
                !check_w128(top->vd_csa_pipe2, held_exp_dot) ||
                !check_w128(top->vd_acc_csa_pipe2, held_exp_acc) ||
                !check_w128(top->vd16_acc_csa_pipe2, held_unified)) {
                std::fprintf(stderr, "PIPE2 MISMATCH at cyc=%d exp_dot=0x%08x exp_acc=0x%08x got_acc=0x%08x\n",
                             cyc, held_exp_dot, held_exp_acc, top->vd_acc_csa_pipe2[0]);
                std::fprintf(stderr, "unified expected=%08x got=%08x\n", held_unified, top->vd16_acc_csa_pipe2[0]);
                std::exit(1);
            }
            pipe_checks++;
        } else if (out_ever_valid) {
            if (!check_w128(top->vd_pipe2, held_exp_dot) ||
                !check_w128(top->vd_csa_pipe2, held_exp_dot) ||
                !check_w128(top->vd_acc_csa_pipe2, held_exp_acc) ||
                !check_w128(top->vd16_acc_csa_pipe2, held_unified)) {
                std::fprintf(stderr, "HOLD MISMATCH at cyc=%d held_acc=0x%08x got_acc=0x%08x\n",
                             cyc, held_exp_acc, top->vd_acc_csa_pipe2[0]);
                std::fprintf(stderr, "unified expected=%08x got=%08x\n", held_unified, top->vd16_acc_csa_pipe2[0]);
                std::exit(1);
            }
            hold_checks++;
        }

        s1_valid = valid_in;
        if (valid_in) {
            s1_exp_dot = exp_dot;
            s1_exp_acc = exp_acc;
            s1_unified = exp_acc + (is16 ? uint32_t(golden_dot8(a_hi, b_hi)) : 0u);
        }
    }

    std::printf("===== VERILATOR 8-VARIANT 1M-CYCLE SUMMARY =====\n");
    std::printf("COMB_CHECKS=%llu\n", static_cast<unsigned long long>(comb_checks));
    std::printf("PIPE2_STREAM_CHECKS=%llu\n", static_cast<unsigned long long>(pipe_checks));
    std::printf("PIPE2_ISOLATION_HOLD_CHECKS=%llu\n", static_cast<unsigned long long>(hold_checks));
    std::printf("VERILATOR_1M_ALL_PASS\n");
    delete top;
    return 0;
}
EOF

verilator --cc --exe --build -O3 -Wall \
    -Wno-DECLFILENAME -Wno-WIDTHEXPAND -Wno-UNUSEDSIGNAL \
    --Mdir "$BUILD_DIR/obj_dir" \
    "./baseline_unit.v" \
    "./vdot_unit.v" \
    "./vdot_unit_csa_comb.v" \
    "./vdot_unit_pipe2.v" \
    "./vdot_unit_csa_pipe2.v" \
    "./vdot_acc_csa_comb.v" \
    "./vdot_acc_csa_pipe2.v" \
    "./vdot16_acc_csa_pipe2.v" \
    "./vdot_all_variants_top.v" \
    --top-module vdot_all_variants_top \
    "$BUILD_DIR/sim_main.cpp" \
    -o Vvdot_sim >/dev/null

"$BUILD_DIR/obj_dir/Vvdot_sim"
