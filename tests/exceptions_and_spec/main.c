#include <stdint.h>
#include <klib.h>
#include "../../sw/include/xs_vdot.h"

/*
 * CIE2026 Finals — 60-Case Cross-Exception, Architectural-State Preservation
 *                  & Out-of-Order Branch-Redirect Speculative Cancellation Suite
 */

typedef struct {
    uint64_t trapped;
    uint64_t mcause;
    uint64_t mepc;
    uint64_t mtval;
    uint64_t expected_pc;
    uint32_t vd_after[4];
    uint32_t v9_after[4];
    uint32_t v16_after[4];
} TrapRecord;

extern void cie_exec_expect_trap(
    uint64_t vtype_raw, uint64_t req_vl, uint64_t vstart_val,
    uint32_t op_kind, TrapRecord *rec
);

extern void cie_speculative_branch_stress(
    const int8_t *a, const int8_t *b, uint32_t *out_words
);

#define MK_VTYPE(sew, lmul) ((uint64_t)(0xC0u | (((sew) & 7u) << 3) | ((lmul) & 7u)))
#define SEW_E8   0u
#define SEW_E16  1u
#define SEW_E32  2u
#define SEW_E64  3u

#define LMUL_M1  0u
#define LMUL_M2  1u
#define LMUL_M4  2u
#define LMUL_M8  3u
#define LMUL_MF8 5u
#define LMUL_MF4 6u
#define LMUL_MF2 7u

static const uint32_t SENTINEL[4] = {
    0x11223344u, 0x55667788u, 0x99aabbccu, 0xddeeff00u
};

static const uint32_t OP_INSTR[10] = {
    0x0294050bu,
    0x0694050bu,
    0x02a4048bu,
    0x06a4048bu,
    0x0094050bu,
    0x0494050bu,
    0x0280080bu,
    0x0680080bu,
    0x0a94050bu,
    0x0e94050bu
};

static int total_cases = 0;
static int passed_cases = 0;

static void check_illegal_case(
    const char *tag, uint64_t vtype_raw, uint64_t req_vl,
    uint64_t vstart_val, uint32_t op_kind, int expect_decode_mtval
) {
    TrapRecord rec;
    total_cases++;
    cie_exec_expect_trap(vtype_raw, req_vl, vstart_val, op_kind, &rec);

    uint64_t exp_mtval = expect_decode_mtval ? (uint64_t)OP_INSTR[op_kind] : 0ULL;
    int vd_preserved = 1;
    for (int i = 0; i < 4; i++) {
        if (rec.vd_after[i] != SENTINEL[i] ||
            rec.v9_after[i] != SENTINEL[i] ||
            rec.v16_after[i] != SENTINEL[i]) {
            vd_preserved = 0;
        }
    }

    int ok = (rec.trapped == 1ULL) &&
             (rec.mcause == 2ULL) &&
             (rec.mepc == rec.expected_pc) &&
             (rec.mtval == exp_mtval) &&
             vd_preserved;

    if (ok) {
        passed_cases++;
    } else {
        printf("[FAIL] %s: trapped=%d mcause=%d mepc=0x%lx(exp 0x%lx) mtval=0x%lx(exp 0x%lx) vd_ok=%d\n",
               tag, (int)rec.trapped, (int)rec.mcause,
               (unsigned long)rec.mepc, (unsigned long)rec.expected_pc,
               (unsigned long)rec.mtval, (unsigned long)exp_mtval, vd_preserved);
    }
}

static void check_post_trap_legal_recovery(void) {
    static const int8_t vec_a[16] __attribute__((aligned(16))) = {
        1, 2, 3, 4, 5, 6, 7, 8,  99, -99, 127, -128, 42, -42, 11, -11
    };
    static const int8_t vec_b[16] __attribute__((aligned(16))) = {
        1, 1, 1, 1, 1, 1, 1, 1, -77,  88, -128, 127, 19,  23, -5,   9
    };
    uint32_t dump[4] __attribute__((aligned(16)));

    xs_enable_vector();

    /* Legal vdot.vv @ e8, m1, vl=16 */
    total_cases++;
    __asm__ volatile (
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vmv.v.i  v10, -1\n\t"
        "vsetivli zero, 16, e8, m1, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOT_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == 36u && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdot_m1: got 0x%x 0x%x 0x%x 0x%x\n", dump[0], dump[1], dump[2], dump[3]);

    /* Legal vdot.vv @ e8, mf2, vl=8 */
    total_cases++;
    __asm__ volatile (
        "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOT_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == 36u && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdot_mf2: got 0x%x\n", dump[0]);

    /* Legal vdotacc.vv @ e8, mf2, vl=8 with non-zero upper old_vd[127:32] cleared to 0 */
    total_cases++;
    uint32_t init_acc[4] __attribute__((aligned(16))) = { 1000u, 0xdeadbeefu, 0xcafebabeu, 0xffffffffu };
    __asm__ volatile (
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vle32.v  v10, (%[pi])\n\t"
        "vsetivli zero, 8, e8, mf2, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOTACC_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pi] "r"(init_acc), [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == 1036u && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdotacc_mf2: got %u\n", dump[0]);

    /* Legal vdotacc.vv 2^32 modular wraparound (0xFFFFFFF0 + 36 = 0x00000014) */
    total_cases++;
    uint32_t wrap_acc[4] __attribute__((aligned(16))) = { 0xfffffff0u, 0x11111111u, 0x22222222u, 0x33333333u };
    __asm__ volatile (
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vle32.v  v10, (%[pi])\n\t"
        "vsetivli zero, 16, e8, m1, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOTACC_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pi] "r"(wrap_acc), [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == 0x00000014u && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdotacc_wrap32: got 0x%x\n", dump[0]);

    /* Legal vdot16.vv @ e8, m1, vl=16 (dot16 = 36 + (-49169) = -49133) */
    total_cases++;
    __asm__ volatile (
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vmv.v.i  v10, -1\n\t"
        "vsetivli zero, 16, e8, m1, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOT16_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == (uint32_t)(-49133) && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdot16_m1: got 0x%x\n", dump[0]);

    /* Legal vdot16acc.vv @ e8, m1, vl=16 with modular accumulation */
    total_cases++;
    uint32_t wrap16_acc[4] __attribute__((aligned(16))) = { 100000u, 0x11111111u, 0x22222222u, 0x33333333u };
    __asm__ volatile (
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vle32.v  v10, (%[pi])\n\t"
        "vsetivli zero, 16, e8, m1, ta, ma\n\t"
        "vle8.v   v8, (%[pa])\n\t"
        "vle8.v   v9, (%[pb])\n\t"
        XS_ASM_VDOT16ACC_VV(v10, v8, v9)
        "vsetivli zero, 4, e32, m1, ta, ma\n\t"
        "vse32.v  v10, (%[pd])\n\t"
        :: [pi] "r"(wrap16_acc), [pa] "r"(vec_a), [pb] "r"(vec_b), [pd] "r"(dump)
        : "v8", "v9", "v10", "memory"
    );
    if (dump[0] == (uint32_t)(100000 - 49133) && dump[1] == 0u && dump[2] == 0u && dump[3] == 0u) passed_cases++;
    else printf("[FAIL] legal_vdot16acc_m1: got %u\n", dump[0]);
}

int main(void) {
    xs_enable_vector();
    printf("===== CIE2026 Finals 60-Case Exception & Speculative-Flush Suite =====\n");

    /* 1. Illegal SEW sweep: e16, e32 @ {m1, mf2} + e64 @ m1 (note: e64,mf2 sets vill=1 on VLEN=128/ELEN=64!) */
    check_illegal_case("sew_e16_m1_vdot",     MK_VTYPE(SEW_E16, LMUL_M1),  8, 0, 0, 0);
    check_illegal_case("sew_e16_m1_vdotacc",  MK_VTYPE(SEW_E16, LMUL_M1),  8, 0, 1, 0);
    check_illegal_case("sew_e16_mf2_vdot",    MK_VTYPE(SEW_E16, LMUL_MF2), 4, 0, 0, 0);
    check_illegal_case("sew_e16_mf2_vdotacc", MK_VTYPE(SEW_E16, LMUL_MF2), 4, 0, 1, 0);
    check_illegal_case("sew_e32_m1_vdot",     MK_VTYPE(SEW_E32, LMUL_M1),  4, 0, 0, 0);
    check_illegal_case("sew_e32_m1_vdotacc",  MK_VTYPE(SEW_E32, LMUL_M1),  4, 0, 1, 0);
    check_illegal_case("sew_e32_mf2_vdot",    MK_VTYPE(SEW_E32, LMUL_MF2), 2, 0, 0, 0);
    check_illegal_case("sew_e32_mf2_vdotacc", MK_VTYPE(SEW_E32, LMUL_MF2), 2, 0, 1, 0);
    check_illegal_case("sew_e64_m1_vdot",     MK_VTYPE(SEW_E64, LMUL_M1),  2, 0, 0, 0);
    check_illegal_case("sew_e64_m1_vdotacc",  MK_VTYPE(SEW_E64, LMUL_M1),  2, 0, 1, 0);
    /* e64,mf2 sets vill=1 per RVV 1.0 (SEW > LMUL * ELEN = 0.5 * 64 = 32) -> Decode vill trap! */
    check_illegal_case("sew_e64_mf2_vill_vdot",    MK_VTYPE(SEW_E64, LMUL_MF2), 2, 0, 0, 1);
    check_illegal_case("sew_e64_mf2_vill_vdotacc", MK_VTYPE(SEW_E64, LMUL_MF2), 2, 0, 1, 1);

    /* 2. Illegal LMUL sweep @ e8 with 8-ALIGNED regs (op6/op7: v16, v8, v0) -> VIMacU trap (mtval=0): 10 cases */
    check_illegal_case("lmul_m2_aligned_vdot",    MK_VTYPE(SEW_E8, LMUL_M2),  16, 0, 6, 0);
    check_illegal_case("lmul_m2_aligned_vdotacc", MK_VTYPE(SEW_E8, LMUL_M2),  16, 0, 7, 0);
    check_illegal_case("lmul_m4_aligned_vdot",    MK_VTYPE(SEW_E8, LMUL_M4),  32, 0, 6, 0);
    check_illegal_case("lmul_m4_aligned_vdotacc", MK_VTYPE(SEW_E8, LMUL_M4),  32, 0, 7, 0);
    check_illegal_case("lmul_m8_aligned_vdot",    MK_VTYPE(SEW_E8, LMUL_M8),  64, 0, 6, 0);
    check_illegal_case("lmul_m8_aligned_vdotacc", MK_VTYPE(SEW_E8, LMUL_M8),  64, 0, 7, 0);
    check_illegal_case("lmul_mf4_vdot",           MK_VTYPE(SEW_E8, LMUL_MF4),  4, 0, 0, 0);
    check_illegal_case("lmul_mf4_vdotacc",        MK_VTYPE(SEW_E8, LMUL_MF4),  4, 0, 1, 0);
    check_illegal_case("lmul_mf8_vdot",           MK_VTYPE(SEW_E8, LMUL_MF8),  2, 0, 0, 0);
    check_illegal_case("lmul_mf8_vdotacc",        MK_VTYPE(SEW_E8, LMUL_MF8),  2, 0, 1, 0);

    /* 3. Unaligned register-group under m2, m4, m8 -> Decode EX_II (mtval = instr): 10 cases */
    check_illegal_case("lmul_m2_unalign_vs2_vdot",    MK_VTYPE(SEW_E8, LMUL_M2), 16, 0, 0, 1);
    check_illegal_case("lmul_m2_unalign_vs2_vdotacc", MK_VTYPE(SEW_E8, LMUL_M2), 16, 0, 1, 1);
    check_illegal_case("lmul_m4_unalign_vs2_vdot",    MK_VTYPE(SEW_E8, LMUL_M4), 32, 0, 0, 1);
    check_illegal_case("lmul_m4_unalign_vs2_vdotacc", MK_VTYPE(SEW_E8, LMUL_M4), 32, 0, 1, 1);
    check_illegal_case("lmul_m8_unalign_vs2_vdot",    MK_VTYPE(SEW_E8, LMUL_M8), 64, 0, 0, 1);
    check_illegal_case("lmul_m8_unalign_vs2_vdotacc", MK_VTYPE(SEW_E8, LMUL_M8), 64, 0, 1, 1);
    check_illegal_case("lmul_m2_unalign_vd_vdot",     MK_VTYPE(SEW_E8, LMUL_M2), 16, 0, 2, 1);
    check_illegal_case("lmul_m2_unalign_vd_vdotacc",  MK_VTYPE(SEW_E8, LMUL_M2), 16, 0, 3, 1);
    check_illegal_case("lmul_m4_unalign_vd_vdot",     MK_VTYPE(SEW_E8, LMUL_M4), 32, 0, 2, 1);
    check_illegal_case("lmul_m4_unalign_vd_vdotacc",  MK_VTYPE(SEW_E8, LMUL_M4), 32, 0, 3, 1);

    /* 4. Illegal vl < 8 sweep @ e8, m1 (vl=0,1,4,7) and @ e8, mf2 (vl=0,1,7) = 14 cases */
    const uint64_t bad_vls_m1[4] = { 0, 1, 4, 7 };
    for (int i = 0; i < 4; i++) {
        check_illegal_case("vl_lt8_m1_vdot",    MK_VTYPE(SEW_E8, LMUL_M1), bad_vls_m1[i], 0, 0, 0);
        check_illegal_case("vl_lt8_m1_vdotacc", MK_VTYPE(SEW_E8, LMUL_M1), bad_vls_m1[i], 0, 1, 0);
    }
    const uint64_t bad_vls_mf2[3] = { 0, 1, 7 };
    for (int i = 0; i < 3; i++) {
        check_illegal_case("vl_lt8_mf2_vdot",    MK_VTYPE(SEW_E8, LMUL_MF2), bad_vls_mf2[i], 0, 0, 0);
        check_illegal_case("vl_lt8_mf2_vdotacc", MK_VTYPE(SEW_E8, LMUL_MF2), bad_vls_mf2[i], 0, 1, 0);
    }

    /* 5. Illegal vstart != 0 sweep (1, 3, 7) -> Decode EX_II (mtval = instr) = 6 cases */
    const uint64_t bad_vstarts[3] = { 1, 3, 7 };
    for (int i = 0; i < 3; i++) {
        check_illegal_case("vstart_nz_vdot",    MK_VTYPE(SEW_E8, LMUL_M1), 8, bad_vstarts[i], 0, 1);
        check_illegal_case("vstart_nz_vdotacc", MK_VTYPE(SEW_E8, LMUL_M1), 8, bad_vstarts[i], 1, 1);
    }

    /* 6. Illegal vill == 1 (reserved vtype = 0x200) -> Decode EX_II (mtval = instr) = 2 cases */
    check_illegal_case("vill_vdot",    0x200ULL, 8, 0, 0, 1);
    check_illegal_case("vill_vdotacc", 0x200ULL, 8, 0, 1, 1);

    /* 7. Illegal masked encoding vm == 0 (op4, op5) -> Decode EX_II (mtval = instr) = 2 cases */
    check_illegal_case("masked_vm0_vdot",    MK_VTYPE(SEW_E8, LMUL_M1), 8, 0, 4, 1);
    check_illegal_case("masked_vm0_vdotacc", MK_VTYPE(SEW_E8, LMUL_M1), 8, 0, 5, 1);

    /* 10. Illegal vdot16/vdot16acc cases: LMUL=mf2 & vl=8 < 16 -> Execution EX_II (mtval=0) */
    check_illegal_case("lmul_mf2_vdot16",    MK_VTYPE(SEW_E8, LMUL_MF2), 8, 0, 8, 0);
    check_illegal_case("lmul_mf2_vdot16acc", MK_VTYPE(SEW_E8, LMUL_MF2), 8, 0, 9, 0);
    check_illegal_case("vl_lt16_vdot16",     MK_VTYPE(SEW_E8, LMUL_M1),  8, 0, 8, 0);
    check_illegal_case("vl_lt16_vdot16acc",  MK_VTYPE(SEW_E8, LMUL_M1),  8, 0, 9, 0);

    /* 8. Post-trap legal execution & 2^32 modular wraparound recovery */
    check_post_trap_legal_recovery();

    /* 9. OoO Branch-Misprediction Speculative Cancellation Stress = 2 cases */
    static const int8_t spec_a[16] __attribute__((aligned(16))) = {
        2, -3, 4, -5, 6, -7, 8, -9, 127, 127, 127, 127, 127, 127, 127, 127
    };
    static const int8_t spec_b[16] __attribute__((aligned(16))) = {
        5,  5, 5,  5, 5,  5, 5,  5, 127, 127, 127, 127, 127, 127, 127, 127
    };
    uint32_t spec_out[9] __attribute__((aligned(16))) = {0};
    cie_speculative_branch_stress(spec_a, spec_b, spec_out);

    uint32_t exp_v10 = (uint32_t)(-1280);
    uint32_t exp_v11 = (uint32_t)(0xfffffff0u + (uint32_t)(63 * (-20)));

    total_cases++;
    if (spec_out[0] == exp_v10 && spec_out[1] == 0u && spec_out[2] == 0u && spec_out[3] == 0u &&
        spec_out[4] == exp_v11 && spec_out[5] == 0u && spec_out[6] == 0u && spec_out[7] == 0u) {
        passed_cases++;
    } else {
        printf("[FAIL] spec_branch_rollback: v10=0x%x(exp 0x%x) v11=0x%x(exp 0x%x)\n",
               spec_out[0], exp_v10, spec_out[4], exp_v11);
    }

    total_cases++;
    if (spec_out[8] == 0u) {
        passed_cases++;
    } else {
        printf("[FAIL] spec_wrong_path_trap_squash: unexpected trap flag=%u\n", spec_out[8]);
    }

    printf("TOTAL_CASES=%d\n", total_cases);
    printf("PASSED_CASES=%d\n", passed_cases);
    if (passed_cases == total_cases) {
        printf("EXCEPTIONS_AND_SPEC_ALL_PASS\n");
        return 0;
    }
    printf("EXCEPTIONS_AND_SPEC_FAIL\n");
    return 1;
}
