# DCIE2026 第二代硬件微架构消融与 PPA 选型报告（NanGate 45nm）

## 1. 消融动机与候选设计

针对现行 8 路点积累加单元 `vdot_acc_csa_pipe2`（`Cut@6`，29 位 Sklansky CPA，133 FFs，NanGate45 延迟 `1,195.66 ps`）的三大瓶颈——**Stage 1 前轻后重时序失衡、高扇出 29 位前缀树、以及 `VLEN=128` 仅消费低 64 位导致的 68 条 `vslidedown.vi` 滑移税**——我们在保持 `CertainLatency(2)` 两级流水契约不变的前提下，构建并对比了三组新候选架构（由 `scripts/gen_vdot_ablation.py` 生成）：

1. **`vdot_acc_csa_pipe2_opt`**（8-term 优化版）：
   - 切分点从 `Cut@6` 下移至 `Cut@4`（Stage 0: `Seq(63,42,28,19,13,9,6,4)`；Stage 1: `Seq(3,2)`），触发器从 `133` 降至 `109`（`-24 FFs`）；
   - Stage 1 重构为 **16 位 Sklansky CPA（列 `3..18`）+ 13 位 `{-1, 0, +1}` 并行进位选择（列 `19..31`）**，消除高 14 列冗余 HA 涟漪；
   - 修复 `vdotDaddaStep` 进位到达深度追踪，补全 `vdotB`（`vs2`）操作数隔离门控。
2. **`vdot16_acc_csa_pipe2_cut6`**（16-term 统一全宽版，`Cut@6`）：
   - 扩展至 16 路有符号 INT8 乘加并**100% 向下兼容 8 路 `vdot.vv` / `vdotacc.vv`**（8-term 模式下高 8 路门控清零后，Baugh-Wooley 反相项自然贡献 $8 \times 32512$，与 16-term 全局偏置 `0xFFF81000` 数学统一，**无需任何偏置切换 Mux**）；
   - Stage 0: `Seq(94,63,42,28,19,13,9,6)`，Stage 1: `Seq(4,3,2)` + 17b CPA（列 `3..19`）+ 12b 进位选择（列 `20..31`），`139 FFs`。
3. **`vdot16_acc_csa_pipe2`**（16-term 统一全宽版，`Cut@4` · **终选锁定方案**）：
   - Stage 0 进一步压至 `Cut@4`（`Seq(94,63,42,28,19,13,9,6,4)`）且低 4 列（`w0..w3`）全部收敛为单比特，总触发器从 `133` 降至 **`109 FFs`**（比 V1 8-term 少 24 个！）；
   - Stage 1 仅保留 2 步 Dadda（`Seq(3,2)`）+ **16 位 4 级 Sklansky CPA（列 `4..19`）+ 12 位 `{-1, 0, +1}` 并行进位选择（列 `20..31`，晚进位 `vdotCarryCpa` 单级 Mux 预选）**。

---

## 2. 同工艺（NanGate 45nm `Nangate45_typ.lib`）综合与功能/形式化结果

所有变体均在与 `SYNTHESIS_LIB_RESULT.txt` 完全一致的 Yosys + ABC `&nf` 流程下综合（无布线负载模型 `WireLoad = none`），同时补充 ABC 扇出缓冲与驱动缩放（`-F 4 -D 900 + buffer + upsize`）对照：

| 模块变体 | 宽度 / 切分 | 触发器 (FFs) | 单元数 (`&nf`) | 面积 (`µm²`) | 关键路径 (`ps`) | 估算 $F_{\max}$ (`MHz`) | 4-Cycle/组合验证 |
| --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `vdot_acc_csa_pipe2`（现行 8-term 基线） | 8-term / `Cut@6` | 133 | 3,437 | 4,271.96 | 1,195.66 | 836.4 | 1,031 组 + Formal |
| `vdot_acc_csa_pipe2_opt`（8-term 优化） | 8-term / `Cut@4` | 109 | 3,482 | 4,241.37 | 1,228.85 | 813.8 | 4,014 组 PASS |
| `vdot_acc_csa_pipe2_opt`（ABC 缓冲 `-D 900`） | 8-term / `Cut@4` | 109 | 3,680 | 4,484.76 | 1,108.08 | 902.5 | — |
| `vdot16_acc_csa_pipe2_cut6`（16-term） | 16-term / `Cut@6` | 139 | 6,505 | 7,744.59 | 1,308.18 | 764.4 | 4,014 组 PASS |
| **`vdot16_acc_csa_pipe2`（16-term 终选，`&nf`）** | **16-term / `Cut@4`** | **109** | **6,390** | **7,786.62** | **1,066.25** | **937.9** | **4,014 组 + 5-Proof + Chisel-SV CEC** |
| **`vdot16_acc_csa_pipe2`（`FA_X1` 映射）** | **16-term / `Cut@4`** | **109** | **2,779** | **6,604.25** | — | — | **ABC `fa_cec=PASS`** |

---

## 3. 选型结论

1. **`vdot16_acc_csa_pipe2`（`Cut@4` + 16b 4 级 CPA）在关键路径与触发器上全面反超 V1 8-term 基线**：`&nf` 关键路径从 `1,195.66 ps`（`836.4 MHz`）降至 **`1,066.25 ps`（`937.9 MHz`，延迟减少 `129.41 ps` / `-10.8%`）**，触发器从 `133` 降至 **`109`（`-18.0%`）**；启用 `extract_fa` 映射 `FA_X1`/`HA_X1` 后面积降至 **`6,604.25 µm²`**。
2. **吞吐率翻倍且 100% 消灭 `vslidedown.vi` 滑移税**：单条 `vdot16.vv` / `vdot16acc.vv` 吃满 `VLEN=128` 物理寄存器全部 16 字节，使 GEMV 与 Tiny-LLM 的点积指令数减半，并彻底释放单通道 `VPPU` 争用。
3. **最终裁决**：锁定 **`vdot16_acc_csa_pipe2`（`Cut@4`, `109 FFs`）** 写入香山 `VIMacU.scala`、译码器及 NEMU 参考模型，同时通过 `run_formal_v2.sh`（5-Proof 含变异自检）与 `run_formal_chisel_equiv.sh`（Chisel-SV 全空间等价 `CHISEL_VDOT_EQUIV=PASS`）和 8 变体 100 万周期 Verilator 验证闭环。
