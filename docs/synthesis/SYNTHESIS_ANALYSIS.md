# vdot 数据通路综合面积与时序分析（总决赛终版）

本文在同一 **Yosys 0.71 通用门级流程** 与 **真实 8×8 有符号乘法口径** 下，完整量化 `vdot.vv` 数据通路从串行链、单拍平衡树、两级朴素流水到 **融合 Baugh-Wooley + TDM Dadda 进位保留树 + 16 位 Sklansky 并行前缀加法器** 的四代微架构演进收益。

---

## 1. 方法、工具与百万周期等价验证

| 项 | 说明 |
| --- | --- |
| 综合工具 | Yosys 0.71（`run_synth.sh`，兼容原生 `yosys` 与 `yowasp-yosys`） |
| 综合流程 | `read_verilog → hierarchy → proc → opt_expr → opt_clean → techmap → opt -fast → flatten → stat → ltp -noff` |
| 算术口径 | 全部模块严格对齐有符号 INT8×INT8（8 项求和 → 19 位无溢出有符号和 → 32 位符号扩展 + 高 96 位清零） |
| 百万周期验证 | `run_verilator.sh` 使用 Verilator C++ 对全部 5 个模块联合运行 **1,000,000 周期流式与随机气泡压力验证**（含 1,000,000 次组合核对、750,120 次 `1 op/cycle` 连续流式核对、249,879 次非 `vdot` 周期操作数门控保持核对），**零失配（`VERILATOR_1M_ALL_PASS`）** |

---

## 2. 五种硬件数据通路实测对比

| 模块 | 微架构方案 | 进位传播链 (CPA) 数 | 流水线触发器数 | 通用门级单元数 (`cells`) | 最长组合路径级数 (`ltp -noff`) | 相对 `baseline_unit` 路径变化 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `baseline_unit` | 8× 独立乘法器 + 7 级串行累加链（单拍） | 15 | 0 | 4,262 | 62 | 基线 |
| `vdot_unit` | 8× 独立乘法器 + 3 级平衡归约树（单拍） | 15 | 0 | 4,192 | 45 | −27.4% |
| `vdot_unit_pipe2` | 两级朴素流水（S0 乘法器 + S1 平衡树 + 双输入门控） | 15 | 148 | 4,469 | 31 | −50.0% |
| `vdot_unit_csa_comb` | 融合 Baugh-Wooley + Dadda-CSA + Sklansky CPA（单拍） | **1** | 0 | **3,172** | 31 | −50.0%（面积 −25.6%） |
| **`vdot_unit_csa_pipe2`** | **两级融合 Baugh-Wooley + TDM Dadda-CSA + 16b Sklansky + 单端乘法湮灭门控** | **1** | **104** | **3,340** | **18** | **路径 −71.0%，面积 −21.6%** |

### 核心架构突破（已同步落地 `VIMacU.scala`）

1. **消除 14/15 条进位传播链（15 CPAs → 1 CPA）**：传统写法先调用 8 个 `a * b`（内部各自含 1 条 16-bit CPA），再用 7 个加法器归约（又含 7 条 17~19-bit CPA）。新方案将 8 组有符号乘法展开为统一 Baugh-Wooley 部分积阵列，把 8 套符号扩展常数合并为单一全局常数 $2^{18} + 2^{11}$，全程通过无进位传播的 3:2/2:2 Dadda 进位保留树压缩，仅在末端保留 **1 个 16 位 Sklansky 并行前缀加法器**（低 3 列已在压缩树内提前收敛为单比特）。
2. **两拍深度精确均衡（Stage 0 = 18 级，Stage 1 = 17 级）**：针对香山 `VimacCfg` 的 `CertainLatency(2)` 约束，在 Dadda 树高度 `6` 处切分流水线（仅需 84 个进位保留触发器 + 19 个输出触发器 + 1 个有效位 = 104 FFs，较原版 `SNReg(128, 2)` 的 256 FFs 减少 **59.4%**），将最长组合路径从 **62 → 45 → 31 → 18 级（缩短 71.0%）**，同时总单元数（含全部触发器与门控）仅 **3,340**，比不带流水寄存器的原版单拍平衡树（4,192）还小 **20.3%**。
3. **双向互斥低功耗门控**：利用单操作数乘法湮灭性质（$0 \times B \equiv 0$），仅用 64 个与门即可在非 `vdot` 周期冻结全部 512 个部分积与后续压缩树翻转；同时在 `VIMacU.scala` 中以 `!inIsVDot` 门控原有双路 `VIMac64b` 的 `io.fire`，避免执行 `vdot.vv` 时触发常规 64 位乘加阵列的无效翻转。

---

## 3. 一键复现

```bash
cd docs/synthesis

# 1. Verilator 1,000,000 周期五变体联合流式与门控验证
./run_verilator.sh

# 2. Yosys 0.71 通用门级综合对比
./run_synth.sh baseline_unit
./run_synth.sh vdot_unit
./run_synth.sh vdot_unit_pipe2
./run_synth.sh vdot_unit_csa_comb
./run_synth.sh vdot_unit_csa_pipe2
```
