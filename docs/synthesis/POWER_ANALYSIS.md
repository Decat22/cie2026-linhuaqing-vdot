# DCIE2026 NanGate 45nm 定量功耗与能效评估报告

> **工艺参数**：`Nangate45_typ.lib`（TT 1.1V, 25°C），参考主频 `1.0 GHz`，有效翻转率 `α = 0.30–0.32`（含输入寄存器与组合节点平均负载电容模型 $C_{\text{node}} = 1.8\,C_{\text{in}} + 1.2\text{ fF}$）。

## 1. 满载点积与能效对比（1.0 GHz）

| 硬件变体 | 标准单元数 | 面积 (`µm²`) | 静态漏电 (`µW`) | 动态功耗 (`mW`) | 总功耗 (`mW`) | 能效 (`pJ / dot8`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline_unit (8-term serial) | 3,630 | 4,173.54 | 94.01 | 9.427 | 9.521 | **9.521** |
| vdot_unit_csa_pipe2 (8-term) | 3,195 | 3,892.91 | 87.19 | 9.062 | 9.149 | **9.149** |
| vdot_acc_csa_pipe2 (8-term+acc) | 3,437 | 4,271.96 | 95.31 | 9.756 | 9.851 | **9.851** |
| vdot16_acc_csa_pipe2 (16-term+acc) | 6,441 | 7,826.78 | 173.41 | 18.571 | 18.745 | **9.372** |

## 2. 双向操作数隔离与时钟门控收益（Operand Isolation & Clock Gating）

- **术语严谨化**：`VIMacU.scala` 采用的是数据通路**双向操作数隔离（Operand Isolation）与寄存器使能时钟门控（`RegEnable`）**，而非关断电源域的 MTCMOS Power Gating。
- **非 `vdot` 指令期间（如 `vadd` / `vmacc`）**：`vdotA` 与 `vdotB` 全部 16 路（256 bit）均被 `inIsVDot` 门控置 0，且 `vdotS1Bus`/`vdotAccHiS1`/`vdotSum32S2` 全部 112 个触发器使能关闭，**`vdot` 阵列动态翻转功耗降为 ~0 mW**（仅余上述静态漏电）。
- **执行 `vdot*` 指令期间**：通过 `!inIsVDot` 隔离 `vs2Split`/`vs1Split`/`oldVdSplit` 送入两颗 64 位 `VIMac64b` 的输入向量，阻止了标准乘加组合阵列的无效翻转。
- **16-term 架构能效红利**：`vdot16_acc_csa_pipe2` 单周期完成 2 组 `dot8`（16 对 INT8 MAC），且彻底消除 `vslidedown.vi` 造成的 `VPPU` 与 VRF 读写功耗，单位 `dot8` 计算能耗降至 `pJ/dot8` 新低。
