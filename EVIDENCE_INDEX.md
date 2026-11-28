# 证据索引

每条结论对应哪个文件、哪一行。评委按这个表可以直接抽查，不用通读全仓库。

---

## A. 阶段一：环境与 vadd.vv 执行分析

| 结论 | 证据文件 | 位置 |
|---|---|---|
| 环境为 Ubuntu 24.04.4 / 8 核 / 15 GiB | `01_phase1/environment/environment_info.txt` | 全文 |
| `make verilog` / `make emu` 成功 | `01_phase1/logs/`（16 份构建日志） | 含失败重试记录 |
| hello 在 NEMU DiffTest 下通过 | `01_phase1/runtime/02_cie2026_hello_difftest_SUCCESS.log` | 末行 `HIT GOOD TRAP` |
| vadd.vv 在 DiffTest 下通过 | `01_phase1/runtime/03_cie2026_vadd_difftest_SUCCESS.log` | 末行 |
| vector_add_i32 全过程连续 8 条提交（`vadd.vv` 在第 6 条，idx 070 / PC 0x80000140） | `01_phase1/runtime/05_vadd_commit_trace.log` | **280-287 行**，`idx 06b→072` |
| 波形 SHA256 | `01_phase1/wave/vadd_15000_17000.fst.sha256` | — |
| PC 命中记录 | `01_phase1/vadd_execution_walkthrough.md` | 波形命中叙述 |
| 执行过程三方交叉验证 | `01_phase1/vadd_execution_walkthrough.md` | 全文（反汇编 / 提交轨迹 / 波形） |
| 反汇编 | `01_phase1/vadd_objdump.txt` | 从最终构建产物恢复 |

---

## B. 阶段二：vdot.vv RTL

| 结论 | 证据文件 | 位置 |
|---|---|---|
| 编码 0x0294050b | `02_phase2/objdump/vdot_official8_objdump.txt` | 对应行 |
| fuOpType = 0x0e0 | `02_phase2/wave/vdot_official8_signal_scan.txt` | `time=23844`，`Vimac.io_in_bits_ctrl_fuOpType` |
| 译码用高 pad 位区分 | `02_phase2/rtl/src/main/scala/xiangshan/backend/decode/VDotType.scala` | `BitPat("b011100000")` |
| 三级平衡归约树 16→17→18→19 | `02_phase2/rtl/src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala` | **85-107 行** |
| 写回旁路，不动 MGU | `02_phase2/rtl/src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala` | **194-215 行**，`outIsVDot` |
| 正数 36 | `02_phase2/tests/results/positive_run.log` | `VDOT_POSITIVE_PASS` |
| 负数 −36 | `02_phase2/tests/results/negative_run.log` | `VDOT_NEGATIVE_PASS` |
| 最大正 131072 / 最大负 −130048 | `02_phase2/tests/results/boundary_run.log` | `BOUNDARY_MAX_POS/NEG_PASS` |
| 高 8 字节被忽略 | 同上 | `VDOT_UPPER_HALF_IGNORED_PASS` |
| 未破坏 vmul/vadd | `02_phase2/tests/results/rvv_vadd_regression.log` | `VECTOR_ADD_PASS` |
| **FU 延迟 = 2 拍** | `02_phase2/wave/vdot_official8_wave_evidence.txt` | `23844`（io_in_valid）→`23848`（io_out_valid），时钟 2 ps |
| 结果寄存器值 0x00020000 | 同上 | `23846` `vdotResult_r` |

### B.1 延迟那一条怎么读

```
23844 ps   Vimac.io_in_valid = 1     ← 输入有效
23846 ps   Vimac.vdotResult_r        ← 内部寄存级
23848 ps   Vimac.io_out_valid = 1    ← 输出有效
```

FST 时间戳步长 2 ps（相邻采样的差值恒为 2），即时钟周期 2 ps。23844→23848 = **2 个时钟周期**，与 `VimacCfg` 的 `CertainLatency(2)` 一致。

这是**功能单元内部**的延迟，不含旁路返回到下一次发射的开销。后者由 `03_phase3/latency/` 的依赖链实验测。

---

## C. 阶段三：协同仿真

| 结论 | 证据文件 |
|---|---|
| 6 类合法输入 DiffTest 通过 | `03_phase3/cosim/STEP5D_*.log`、`STEP5E_*.log`、`STEP5F_*.log`、`STEP5V_*.log` |
| 非法 SEW=e16 触发 illegalInstr | `03_phase3/cosim/STEP5H_VDOT_ILLEGAL_E16_DIFFTEST.log` |
| mtval 必须为 0 | `03_phase3/cosim/STEP5Q_VDOT_ILLEGAL_E16_DIFFTEST_V2.log` |
| mtval 根因：`cpu-exec.c` 从 `prev_s->isa.instr.val` 恢复 | `03_phase3/cosim/STEP5I_MTVAL_PROVENANCE_AUDIT.log`（897 行，含 NEMU EX_II / mtval plumbing 源码摘录）；写入点穷举见 `03_phase3/nemu/STEP5L_MTVAL_EFFECTIVE_SOURCE_AUDIT.log`（2664 行） |
| 标准 RVV vadd 回归通过 | `03_phase3/cosim/STEP5U_STANDARD_RVV_VADD_NEMU_V2.log` |
| NEMU 参考模型 | `03_phase3/nemu/NEMU_PHASE3_VDOT_FINAL.patch` |
| RVV 等价基线 DiffTest 通过 | `03_phase3/baseline/STEP6D_*`、`STEP6G_*` |

---

## D. 阶段三：性能

| 结论 | 证据文件 | 数值 |
|---|---|---|
| compute 吞吐加速比 | `03_phase3/perf/STEP7D_PERFORMANCE_SAMPLES.csv` | **4.769517×** |
| e2e 加速比 | 同上 | **1.432995×** |
| custom 269 cycles / 256 op | 同上 | 1.051 cycles/op |
| baseline 1283 cycles / 256 op | 同上 | 5.012 cycles/op |
| 指令数 5→1 | `03_phase3/perf/STEP7C_PERF_BENCHMARK_OBJDUMP.txt` | 静态计数 |
| 计数器本身可信 | `03_phase3/perf/STEP7B_COUNTER_RUNTIME_SANITY.log` | 见下面「口径」 |

### D.1 口径（必须一起引用）

> 4.77× 是**稳态计算吞吐**加速比，主要来自指令数从 5 条压到 1 条；**不是单指令延迟加速比**。

这句话在 `03_phase3/perf/STEP7E_PHASE3_PERFORMANCE_FINAL_INTERPRETATION.txt` 与 `STEP7F_..._FINAL_STATUS.txt` 里都有原文。

---

## E. 综合

| 结论 | 证据文件 | 数值 |
|---|---|---|
| 平衡树等效门数 | `docs/synthesis/vdot_unit_final.log` | 3,736 |
| 串行链等效门数 | `docs/synthesis/baseline_unit_final.log` | 3,806 |
| 关键路径级数 | 同上 `ltp` | 45 vs 62（−27.4%） |
| ABC 重组会把差异抹平 | `docs/synthesis/SYNTHESIS_ANALYSIS.md` §4 | 47 vs 47 |
| 一键复现 | `docs/synthesis/run_synth.sh` | `vdot_unit|cells=3736|gates=3736|path=45` |

**口径**：等效门数（`$_AND_`/`$_OR_`/`$_XOR_`），**不是 µm²**。µm² 需要工艺库，见 `docs/synthesis/SYNTHESIS_LIBRARY.md`。

---

## F. 第二轮（延迟口径）

| 结论 | 证据文件 | 性质 |
|---|---|---|
| vdot FU 内部延迟 = 2 拍 | `02_phase2/wave/vdot_official8_wave_evidence.txt`，23844 / 23848 ps，时钟 2 ps | **实测** |
| L(vadd) = 1.53 拍（差分基准） | `03_phase3/latency/latency.S` 探针 A，49 周期 ÷ 32 | **实测** |
| 依赖链 L(vdot) = 6.03 拍 | 同上，探针 B，242 ÷ 32 − 1.53 | **实测** |
| 依赖链 L(基线) = 21.69 拍 | 同上，探针 C，743 ÷ 32 − 1.53 | **实测** |
| **延迟加速比 3.60×** | 21.69 ÷ 6.03，见 `docs/latency_analysis.md` §3 | **实测** |
| 吞吐 4.77× | `03_phase3/perf/STEP7D_PERFORMANCE_SAMPLES.csv` | **实测** |

### F.1 原始数据

原始日志：`03_phase3/latency/STEP8A_LATENCY_RUN.log`（27482 行）
摘要：`03_phase3/latency/STEP8A_LATENCY_SUMMARY.txt`

```
SAMPLES=3
ITERATIONS_PER_SAMPLE=32
RAW_VADD_CHAIN_CYCLES=[49, 49, 49]
RAW_VDOT_CHAIN_CYCLES=[242, 242, 242]
RAW_BASELINE_CHAIN_CYCLES=[743, 743, 743]
L_VADD_CYCLES=1.53
L_VDOT_CYCLES=6.03
L_BASELINE_DOT_CYCLES=21.69
LATENCY_SPEEDUP=3.5959
```

三个样本完全一致，说明仿真器是确定性的；因此报单值 3.60×。

### F.2 仍待运行

| 实验 | 命令 | 产出 |
|---|---|---|
| 随机化 N 组 | `03_phase3/tests/random/run_random.sh` | `STEP8B_RANDOM_SUMMARY.txt` |
| 工艺库 µm² | `docs/synthesis/run_synth_lib.sh` | `SYNTHESIS_LIB_RESULT.txt` |

---

## G. 提交完整性

| 项 | 文件 |
|---|---|
| 三阶段文档 | `docs/香山 Kunminghu V2 自定义 vdot.vv 指令设计与验证全阶段文档.pdf` |
| 三阶段录屏 | 官网提交（`1_项目演示视频.zip`），本仓库不含大文件 |
| 代码仓库 | 本仓库 |
| 全树校验 | `CHECKSUMS_FINAL_ACTIVE_TREE.txt` + `CHECKSUM_VERIFY_FINAL_ACTIVE_TREE.txt` |
| 行尾一致性（跨平台校验通过的前提） | `.gitattributes`（`* -text`） |
