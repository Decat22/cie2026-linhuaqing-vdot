# vdot / vdotacc 数据通路综合面积、时序与形式化验证分析（总决赛终版：通用门级 + NanGate45 45nm 双口径）

本文在同一 **8×8 有符号乘法与 32 位输出口径** 下，采用 **Yosys 0.71 通用门级** 与 **NanGate45（45nm 开源标准单元库 `NangateOpenCellLibrary_typical.lib`）NLDM 静态时序** 双口径，完整量化点积数据通路从串行链、单拍平衡树、两级朴素流水、纯 `vdot.vv` 两级融合 CSA（`vdot_unit_csa_pipe2`）到 **融合 32 位 `old_vd` 累加的 `vdot.vv + vdotacc.vv` 统一两级融合 CSA（`vdot_acc_csa_pipe2`，严格镜像 `VIMacU.scala`）** 的微架构演进收益。

## 1. 方法、工具与双重正确性验证（百万周期仿真 + 数学形式化证明）

| 项 | 说明 |
| --- | --- |
| 综合与静态时序工具 | Yosys 0.71 + ABC NLDM `stime -p`（标准单元库：`NangateOpenCellLibrary_typical.lib`，TT 1.1V 25°C，`WireLoad = "none"`） |
| 通用门级口径 | `bash ./run_synth.sh <mod>`（不经 ABC 逻辑重组，直接反映 RTL 拓扑单元数与最长组合逻辑级数 `ltp -noff`） |
| 45nm 工艺库口径 | `bash ./run_synth_lib.sh ./Nangate45_typ.lib`（默认遍历全部 7 个变体，输出 `cells`、`area_um2` 及 ABC `stime -p` NLDM 关键路径至 `SYNTHESIS_LIB_RESULT.txt`） |
| iverilog 功能回归 | `tb_vdot_units.v` 联合验证全部 **7 个变体**（7 组定向 + 1,024 组随机 `vdot`/`vdotacc` 与门控保持，**`PASS=1031 FAIL=0`**） |
| Verilator 百万周期验证 | `bash ./run_verilator.sh` 联合仿真全部 **7 个模块 1,000,000 周期**（含 1,000,000 次组合核对、749,650 次 `1 op/cycle` 连续流式核对、250,349 次高半区随机干扰与非点积周期门控保持核对），**零失配（`VERILATOR_1M_ALL_PASS`）** |
| 5 项数学形式化等价证明 | `bash ./run_formal.sh` 基于 Yosys SAT + ABC CEC 与网表 DAG 归纳位权守恒审计，完成全部 5 项定理穷举证明（`FORMAL_EQUIV_RESULT.txt`：**`ALL_5_THEOREMS_PROVED_100_PERCENT_BIT_EXACT`**） |

## 2. 七种硬件数据通路双口径实测对比

| 模块 | 微架构方案（功能覆盖） | CPA 链数 | 通用门级单元数 | 通用门级路径级数 | NanGate45 单元数 | NanGate45 面积 (`µm²`) | NanGate45 NLDM 关键路径 (`ps`) | 路径倒数换算频率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_unit` | 8× 乘法器 + 7 级串行累加链（单拍 `vdot`） | 15 | 4,262 | 62 | 3,630 | 4,173.54 | 1,829.62 | 546.6 MHz |
| `vdot_unit` | 8× 乘法器 + 3 级平衡归约树（单拍 `vdot`） | 15 | 4,192 | 45 | 3,632 | 4,248.29 | 1,300.11 | 769.2 MHz |
| `vdot_unit_pipe2` | 两级朴素流水（S0 乘法 + S1 平衡树，148 FFs，`vdot`） | 15 | 4,469 | 31 | 4,018 | 5,023.94 | 1,016.66 | 983.6 MHz |
| `vdot_unit_csa_comb` | 融合 Baugh-Wooley + Dadda-CSA + 16b Sklansky（单拍 `vdot`） | **1** | **3,172** | 31 | 2,785 | **3,242.01** | 1,402.44 | 713.0 MHz |
| **`vdot_unit_csa_pipe2`** | **两级融合 Baugh-Wooley + TDM Dadda-CSA + 16b Sklansky（104 FFs，纯 `vdot`）** | **1** | **3,340** | **18** | 3,195 | **3,892.91** | **963.69** | **1,037.7 MHz** |
| `vdot_acc_csa_comb` | 融合 Baugh-Wooley + `old_vd` CSA 注入 + 29b Sklansky（单拍 `vdot+vdotacc`） | **1** | 3,440 | 33 | 2,976 | 3,465.18 | 1,686.46 | 593.0 MHz |
| **`vdot_acc_csa_pipe2`** | **两级融合 Baugh-Wooley + `old_vd` CSA + 29b Sklansky（133 FFs，V1 8-term 终版）** | **1** | **3,623** | **18** | 3,437 | **4,271.96** | **1,195.66** | **836.4 MHz** |

> 注：以上为第一代 8-term 7 变体基线对比；第二代统一全宽 16-term 终版（`vdot16_acc_csa_pipe2`，109 FFs，`&nf` `7,786.62 µm² / 1,066.25 ps`，`FA_X1` 映射 `6,604.25 µm²`，以及 Chisel-SV 全空间等价验证）请见 [SYNTHESIS_V2_ABLATION.md](SYNTHESIS_V2_ABLATION.md)、[SYNTHESIS_LIB_RESULT.txt](SYNTHESIS_LIB_RESULT.txt) 与 [POWER_ANALYSIS.md](POWER_ANALYSIS.md)。

> 口径说明：表中全部工艺库数据由仓库内 `run_synth_lib.sh` 同一流程复跑。延迟来自 ABC `stime -p` 的 NanGate45 NLDM 估算，`WireLoad = "none"`，不含后端布线寄生和时钟不确定度。频率列只是 `1 / delay` 的换算，不代表已完成布局布线或硅片时序签核。
> 2. `run_synth_lib.sh` 默认面积导向映射（`&nf` + `stime -p`）在 `SYNTHESIS_LIB_RESULT.txt` 中给出 7 变体基准：`baseline_unit`（`3,630` cells / `4,173.54 µm²` / `1,829.62 ps`）、`vdot_unit`（`3,632` / `4,248.29 µm²` / `1,300.11 ps`）、`vdot_unit_pipe2`（`4,018` / `5,023.94 µm²` / `1,016.66 ps`）、`vdot_unit_csa_comb`（`2,785` / `3,242.01 µm²` / `1,402.44 ps`）、`vdot_unit_csa_pipe2`（`3,195` / `3,892.91 µm²` / `963.69 ps`）、`vdot_acc_csa_comb`（`2,976` / `3,465.18 µm²` / `1,686.46 ps`）、`vdot_acc_csa_pipe2`（`3,437` / `4,271.96 µm²` / `1,195.66 ps`）。
> 3. NanGate45 NLDM 延迟由 ABC `stime -p` 在 `WireLoad = "none"` 下基于标准单元输入电容与非线性延迟表直接测算（不含后端布线寄生与时钟不确定度），用于严格同口径横向对比各微架构的物理时序与面积特征。

## 3. 核心量化结论

1. **融合 CSA 在面积和逻辑深度上有收益**：`vdot_unit_csa_pipe2` 将 15 条进位传播链收敛为 1 条，通用门级路径从 62 级降至 18 级。NanGate45 同口径综合面积为 **3,892.91 µm²**，比串行基线低 **6.7%**，比两级朴素流水低 **22.5%**；当前流程估算的关键路径为 **963.69 ps**，比串行基线低 **47.3%**。
2. **融合累加的面积收益伴随时序代价**：`vdot_acc_csa_pipe2` 将 `old_vd[31:0]` 和偏置注入同一棵 CSA 树，面积为 **4,271.96 µm²**，较纯点积两级 CSA 增加 **9.7%**，同口径估算关键路径从 **963.69 ps** 增至 **1,195.66 ps**。它仍比两级朴素流水面积低 **15.0%**，通用门级逻辑深度保持 18 级。GEMV 指令数收益应按具体内核和采样结果报告。
3. **100% 形式化数学证明闭环**：`FORMAL_EQUIV_RESULT.txt` 完整证明了：（Proof 1）有符号 Baugh-Wooley 部分积与全/半加器单元精确性；（Proof 2）497 FA + 32 HA 进位保留网表位权严格守恒及 29 位 Sklansky CPA 模 $2^{32}$ 等价；（Proof 3）顶层 `old_vd` 符号化叠加、8 路乘加及高 64 位源操作数忽略在全 $2^{385}$ 输入锥上与行为级规范 100% 位级等价；（Proof 4）`in_is_vdotacc=0` 时在全 $2^{384}$ 输入空间上向后兼容 `vdot_unit_csa_comb`；（Proof 5）两级流水重定时、操作数门控与气泡保持在全 $2^{771}$ 状态空间上与组合黄金模型完全一致。
