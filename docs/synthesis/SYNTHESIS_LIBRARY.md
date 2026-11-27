# 工艺库级综合（µm²）——待执行的最后一步

## 现状

`SYNTHESIS_ANALYSIS.md` 报的是：

```
vdot_unit      cells=3736  path=45
baseline_unit  cells=3806  path=62
```

这是 **Yosys 通用门级**（`techmap` 到 `$_AND_`/`$_OR_`/`$_XOR_`），产出的是**等效门数**。它足够支撑「平衡树比串行链少 1.8% 面积、短 27.4% 路径」这个**相对结论**，但不能回答「你这个单元有多少 µm²」。

评分对手里有人报了 **671 µm²**，也有人用 NanGate45 + ASAP7 **双库交叉**。这一项补的就是它。

## 为什么没做完

执行环境无外网访问（GitHub / PyPI 均不可达），无法获取 Liberty 文件；且 Liberty 文件不在本仓库内（它是 PDK 资产，不应提交进代码仓库）。本文件给出可一条命令复现的流程。

## 获取 Liberty（三种，任选）

### 方案 A：NanGate45（与 OpenROAD 默认流程一致，最常见）

```bash
# OpenROAD-flow-scripts 里的开源 45nm 库
wget -O Nangate45_typ.lib \
  https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/nangate45/lib/Nangate45_typ.lib

# 大小约 10 MB。若 GitHub 直连慢，用任一 GitHub 镜像前缀替换域名即可。
```

同时记得拿同类库文件 `Nangate45.lib` 的 `.lef` 不需要 —— 只做面积/时序综合只要 `.lib`。

### 方案 B：sky130（SkyWater 开源 PDK，Google 托管）

```bash
wget -O sky130_fd_sc_hd__tt_025C_1v80.lib \
  https://raw.githubusercontent.com/google/skywater-pdk-libs-sky130_fd_sc_hd/main/timing/sky130_fd_sc_hd__tt_025C_1v80.lib
```

### 方案 C：机器上已经装了 OpenROAD / OpenLane / PDK

```bash
find / -name "*.lib" 2>/dev/null | grep -iE "nangate|sky130|asap7|osu" | head
```

## 执行

```bash
cd docs/synthesis
./run_synth_lib.sh ./Nangate45_typ.lib
```

输出 `SYNTHESIS_LIB_RESULT.txt`：

```
vdot_unit|lib=Nangate45_typ.lib|cells=NNN|area_um2=NNN.NNNN|path_levels=NN
baseline_unit|lib=Nangate45_typ.lib|cells=NNN|area_um2=NNN.NNNN|path_levels=NN
```

## 拿到结果后怎么用

1. **报绝对面积**：`vdot_unit` 的 µm² —— 这是「新增数据通路占多少硅面积」的直接答案。
2. **报相对收益**：两个数的比值，与门级那 1.8% 对照。若方向一致，说明门级结论在真实工艺下成立；若不一致，以工艺库为准，并把门级那段的措辞改成「等效门数口径」。
3. **报频点**：若想做频率估算，需要单元延迟模型。`abc -liberty` 之后用
   ```bash
   yowasp-yosys -p "read_verilog vdot_unit.v; synth -top vdot_unit; dfflibmap -liberty $LIB; abc -liberty $LIB; stat -liberty $LIB"
   ```
   Yosys 0.70 的 `stat -liberty` 只补面积，**不补路径 ns**。要 ns 必须有 OpenSTA 或 `abc -D <目标延迟>` 做延迟驱动映射后读 `ltp`。**不要在没有 STA 的情况下把路径级数换算成 MHz** —— 那是估算不是测量。

## 报数纪律

| 口径 | 数值来源 | 能不能说成 µm² |
|---|---|---|
| 等效门数 3736 / 3806 | `run_synth.sh`（通用门级） | 不能 |
| µm² 面积 | `run_synth_lib.sh`（工艺库映射） | 能 |
| 关键路径级数 45 / 62 | `ltp`（逻辑级数） | 不能换算成 ns |
| 关键路径 ns | 需 STA 或延迟驱动映射 | 有才能说 |

写文档时按上表逐项标注，不要混口径。
