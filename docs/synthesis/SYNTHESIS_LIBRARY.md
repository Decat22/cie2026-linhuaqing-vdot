# 工艺库级综合（NanGate45 45nm µm² 与 NLDM 时序）

## 实测结果摘要

已接入 OpenROAD 开源 45nm 标准单元库 `NangateOpenCellLibrary_typical.lib`（本地保存为 `Nangate45_typ.lib`，已由 `.gitignore` 忽略 PDK 原始文件），在 Yosys 0.71 + ABC 下完成全部 **7 种硬件数据通路变体**（覆盖纯 `vdot.vv` 五代演进及融合 `vdot.vv + vdotacc.vv` 的终版统一通路）的面积导向综合（`SYNTHESIS_LIB_RESULT.txt`）与 NLDM 静态时序评估：

| 模块 | 功能范围 | 面积 (`µm²`) | NLDM 关键路径 (`ps`) |
| --- | --- | ---: | ---: | ---: | --- |
| `baseline_unit` | `vdot.vv`（单拍串行链） | 4,173.54 | 1,829.62 |
| `vdot_unit` | `vdot.vv`（单拍平衡树） | 4,248.29 | 1,300.11 |
| `vdot_unit_pipe2` | `vdot.vv`（朴素两级流水） | 5,023.94 | 1,016.66 |
| `vdot_unit_csa_comb` | `vdot.vv`（单拍融合 CSA） | **3,242.01** | 1,402.44 |
| **`vdot_unit_csa_pipe2`** | **`vdot.vv`（两级融合 CSA，104 FFs）** | **3,892.91** | **963.69** |
| `vdot_acc_csa_comb` | `vdot + vdotacc`（单拍融合 CSA） | 3,465.18 | 1,686.46 |
| **`vdot_acc_csa_pipe2`** | **`vdot + vdotacc`（两级融合 CSA，133 FFs，镜像 `VIMacU.scala`）** | **4,271.96** | **1,195.66** |

## 一键复现步骤

```bash
cd docs/synthesis

# 1. 下载 OpenROAD NanGate45 标准单元库（约 6.4 MB）
curl -fsSL -o Nangate45_typ.lib \
  https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib

# 2. 运行全部 7 个模块的标准单元库面积综合
bash ./run_synth_lib.sh ./Nangate45_typ.lib \
  baseline_unit vdot_unit vdot_unit_pipe2 \
  vdot_unit_csa_comb vdot_unit_csa_pipe2 \
  vdot_acc_csa_comb vdot_acc_csa_pipe2
```
