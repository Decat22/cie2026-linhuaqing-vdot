# vdot / vdotacc 数据通路综合面积、时序与形式化验证分析（总决赛终版：通用门级 + NanGate45 45nm 双口径）

本文在同一 **8×8 有符号乘法与 32 位输出口径** 下，采用 **Yosys 0.71 通用门级** 与 **NanGate45（45nm 开源标准单元库 `NangateOpenCellLibrary_typical.lib`）NLDM 静态时序** 双口径，完整量化点积数据通路从串行链、单拍平衡树、两级朴素流水、纯 `vdot.vv` 两级融合 CSA（`vdot_unit_csa_pipe2`）到 **融合 32 位 `old_vd` 累加的 `vdot.vv + vdotacc.vv` 统一两级融合 CSA（`vdot_acc_csa_pipe2`，严格镜像 `VIMacU.scala`）** 的微架构演进收益。

## 1. 方法、工具与双重正确性验证（百万周期仿真 + 数学形式化证明）

| 项 | 说明 |
| --- | --- |
| 综合与静态时序工具 | Yosys 0.71 + ABC NLDM `stime -p`（标准单元库：`NangateOpenCellLibrary_typical.lib`，TT 1.1V 25°C，`WireLoad = "none"`） |
| 通用门级口径 | `bash ./run_synth.sh <mod>`（不经 ABC 逻辑重组，直接反映 RTL 拓扑单元数与最长组合逻辑级数 `ltp -noff`） |
| 45nm 工艺库口径 | `bash ./run_synth_lib.sh ./Nangate45_typ.lib ...`（面积导向映射 `SYNTHESIS_LIB_RESULT.txt`）及 ABC `&nf` / `dch -f; map` 延迟驱动静态时序（含 `DFF_X1` 触发器面积） |
| Verilator 百万周期验证 | `bash ./run_verilator.sh` 联合仿真全部 **7 个模块 1,000,000 周期**（含 1,000,000 次组合核对、749,650 次 `1 op/cycle` 连续流式核对、250,349 次高半区随机干扰与非点积周期门控保持核对），**零失配（`VERILATOR_1M_ALL_PASS`）** |
| 5 项数学形式化等价证明 | `bash ./run_formal.sh` 基于 Yosys SAT + ABC CEC 与网表 DAG 归纳位权守恒审计，完成全部 5 项定理穷举证明（`FORMAL_EQUIV_RESULT.txt`：**`ALL_5_THEOREMS_PROVED_100_PERCENT_BIT_EXACT`**） |

## 2. 七种硬件数据通路双口径实测对比

| 模块 | 微架构方案（功能覆盖） | CPA 链数 | 通用门级单元数 | 通用门级路径级数 | NanGate45 面积导向 (`µm²`) | NanGate45 时序评估面积 (`µm²`) | NanGate45 NLDM 关键路径 (`ps`) | 45nm 估算主频上限 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `baseline_unit` | 8× 乘法器 + 7 级串行累加链（单拍 `vdot`） | 15 | 4,262 | 62 | 4,173.54 | 4,165.56 | 1,883.15 | 531 MHz |
| `vdot_unit` | 8× 乘法器 + 3 级平衡归约树（单拍 `vdot`） | 15 | 4,192 | 45 | 4,248.29 | 4,252.81 | 1,343.98 | 744 MHz |
| `vdot_unit_pipe2` | 两级朴素流水（S0 乘法 + S1 平衡树，148 FFs，`vdot`） | 15 | 4,469 | 31 | 5,023.94 | 5,100.55 | 1,023.01 | 977 MHz |
| `vdot_unit_csa_comb` | 融合 Baugh-Wooley + Dadda-CSA + 16b Sklansky（单拍 `vdot`） | **1** | **3,172** | 31 | **3,242.01** | **3,313.56** | 1,315.91 | 760 MHz |
| **`vdot_unit_csa_pipe2`** | **两级融合 Baugh-Wooley + TDM Dadda-CSA + 16b Sklansky（104 FFs，纯 `vdot`）** | **1** | **3,340** | **18** | **3,892.91** | **3,951.16** | **882.93** | **1.13 GHz** |
| `vdot_acc_csa_comb` | 融合 Baugh-Wooley + `old_vd` CSA 注入 + 29b Sklansky（单拍 `vdot+vdotacc`） | **1** | 3,440 | 33 | 3,465.18 | 3,593.13 | 1,456.41 | 687 MHz |
| **`vdot_acc_csa_pipe2`** | **两级融合 Baugh-Wooley + `old_vd` CSA + 29b Sklansky（133 FFs，`VIMacU.scala` 终版）** | **1** | **3,623** | **18** | **4,271.96** | **4,349.63** | **885.28** | **1.13 GHz** |

> 口径说明：
> 1. 表中前 5 行时序评估列为 Yosys 默认 `&nf` + 驱动尺寸调整口径；`vdot_acc_csa_pipe2` 因末级扩展为 29 位 Sklansky 前缀树（5 级前缀、最大扇出 15），在面积优先 `&nf` 映射下为 `4,342.18 µm² / 1,075.77 ps`（`930 MHz`），在 ABC 延迟优先映射（`dch -f; map`）下仅以 `4,349.63 µm²`（`+0.17%` 面积）即达 **`885.28 ps`（`1.13 GHz`）**，进一步开启缓冲与尺寸调整（`buffer; upsize; dnsize`）后可达 **`694.25 ps`（`1.44 GHz`，`4,604.19 µm²`）**（同条件下 `vdot_unit_csa_pipe2` 可达 **`570.61 ps` / `1.75 GHz`**）。
> 2. NanGate45 NLDM 延迟由 ABC `stime -p` 在 `WireLoad = "none"` 下基于标准单元输入电容与非线性延迟表直接测算（不含后端布线寄生与时钟不确定度），用于严格同口径横向对比各微架构的物理时序与面积特征。

## 3. 核心量化结论

1. **消除 14/15 条进位传播链，纯 `vdot.vv` 面积反降 5.1%–22.5%，关键路径缩短 53.1%**：将 8 组有符号 INT8 乘法融合为单一 Baugh-Wooley 阵列并经 Dadda 树压缩至单条 16 位 Sklansky 前缀加法器后，`vdot_unit_csa_pipe2`（含 104 个触发器）在 45nm 下面积仅 **3,892.91–3,951.16 µm²**，关键路径降至 **882.93 ps（1.13 GHz）**，较串行基线缩短 **53.1%**，面积较朴素两级流水（`5,023.94 µm²`）减少 **22.5%**。
2. **仅增加 9.7% 硅面积即无损融合 32 位 `vdotacc.vv`，保持 18 级逻辑深度与 1.13 GHz 时序**：在 `VIMacU.scala` 终版对应的 `vdot_acc_csa_pipe2` 中，32 位 `old_vd[31:0]` 与全局偏置 `0xFFFC0800` 被直接吸收进同一棵进位保留树（497 个全加器 + 32 个半加器），不增加任何额外串联加法器，通用门级最长路径**仍保持 18 级**；45nm 面积导向硅面积为 **4,271.96 µm²**（比不支持累加的朴素两级流水 `5,023.94 µm²` 仍小 **15.0%**），延迟优先映射下以 **4,349.63 µm²** 达成 **885.28 ps（1.13 GHz）**，在软件端换来 `16×64` GEMV 退休指令数从 `509` 条进一步压降至 **约 `352–361` 条**（零循环内 `vsetivli` 切换、零 `vadd.vv` 归约）。
3. **100% 形式化数学证明闭环**：`FORMAL_EQUIV_RESULT.txt` 完整证明了：（Proof 1）有符号 Baugh-Wooley 部分积与全/半加器单元精确性；（Proof 2）497 FA + 32 HA 进位保留网表位权严格守恒及 29 位 Sklansky CPA 模 $2^{32}$ 等价；（Proof 3）顶层 `old_vd` 符号化叠加、8 路乘加及高 64 位源操作数忽略在全 $2^{385}$ 输入锥上与行为级规范 100% 位级等价；（Proof 4）`in_is_vdotacc=0` 时在全 $2^{384}$ 输入空间上向后兼容 `vdot_unit_csa_comb`；（Proof 5）两级流水重定时、操作数门控与气泡保持在全 $2^{771}$ 状态空间上与组合黄金模型完全一致。
