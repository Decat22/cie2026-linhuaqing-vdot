# 工艺库级综合（NanGate45 45nm µm² 与 NLDM 时序）

## 实测结果摘要

已接入 OpenROAD 开源 45nm 标准单元库 `NangateOpenCellLibrary_typical.lib`（本地保存为 `Nangate45_typ.lib`，已由 `.gitignore` 忽略 PDK 原始文件），在 Yosys 0.71 + ABC 下完成全部 5 种硬件结构的面积导向综合（`SYNTHESIS_LIB_RESULT.txt`）与延迟驱动静态时序评估：

| 模块 | 面积导向硅面积 (`µm²`) | 时序导向硅面积 (`µm²`，含 DFF) | ABC NLDM 关键路径延迟 (`ps`) |
| --- | ---: | ---: | ---: |
| `baseline_unit` | 4,173.54 | 4,165.56 | 1,883.15 |
| `vdot_unit` | 4,248.29 | 4,252.81 | 1,343.98 |
| `vdot_unit_pipe2` | 5,023.94 | 5,100.55 | 1,023.01 |
| `vdot_unit_csa_comb` | 3,242.01 | 3,313.56 | 1,315.91 |
| **`vdot_unit_csa_pipe2`** | **3,892.91** | **3,951.16** | **882.93** |

## 一键复现步骤

```bash
cd docs/synthesis

# 1. 下载 OpenROAD NanGate45 标准单元库（约 6.4 MB）
curl -fsSL -o Nangate45_typ.lib \
  https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib

# 2. 运行标准单元库面积综合
./run_synth_lib.sh ./Nangate45_typ.lib baseline_unit vdot_unit vdot_unit_pipe2 vdot_unit_csa_comb vdot_unit_csa_pipe2
```
