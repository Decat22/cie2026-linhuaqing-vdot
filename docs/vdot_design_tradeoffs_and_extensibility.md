# `vdot` / `vdotacc` / `vdot16` / `vdot16acc` 设计取舍与扩展路径分析

本文说明香山昆明湖 V2 中 4 条自定义点积指令（第一代 8-term `vdot.vv`/`vdotacc.vv` 演进至第二代 16-term 统一全宽 `vdot16.vv`/`vdot16acc.vv`）的微架构取舍、合法性约束、物理综合表现，以及向更高 SEW/VLEN 扩展的可行路径。

---

## 1. 为什么采用两级融合 Baugh-Wooley + TDM Dadda CSA，而不是独立乘法器与平衡树/串行链

### 1.1 三代数据通路演进

8 项 INT8 乘积求和（以及 `vdotacc.vv` 的 32 位 `old_vd[31:0]` 累加）在硬件上有三种典型组织方式：

1. **串行累加链（`baseline_unit`，未采用）**：8 个独立 8×8 乘法器（含 8 条局部进位传播加法器 CPA）后接 7 级串联加法器（7 条 CPA），共 **15 条 CPA**，通用门级最长路径达 **62 级**。
2. **两级/单拍平衡归约树（`vdot_unit` / `vdot_unit_pipe2`，早期原型）**：将 7 个加法器重排为 3 级二叉树，通用门级路径降至 **45 级**（单拍）或 **31 级**（朴素两级流水），但仍保留 **15 条独立 CPA**，且未融合 `old_vd[31:0]` 累加。
3. **两级融合 Baugh-Wooley + 延时平衡（TDM）Dadda CSA + 单 29 位 Sklansky CPA（`vdot_acc_csa_pipe2`，终版 `VIMacU.scala:68-235`）**：
   - 将 8 个有符号 INT8×INT8 乘法器展开为统一 Baugh-Wooley 部分积阵列，并把 `vdotacc.vv` 的 32 位 `old_vd[31:0]` 与全局符号修正偏置 `0xFFFC0800`（$= 2^{32} - 2^{18} + 2^{11}$）直接注入同一棵 CSA 进位保留树。
   - 配合 `VimacCfg` 的 `CertainLatency(2)` 流水线划分：
     - **Stage 0**：将第 0–19 列（8×8 Baugh-Wooley 部分积 + $2^{11}$ + `old_vd[18:0]`）从最大列高 65 压缩至 6（其中第 0–2 列直接压成单比特最终和），寄存器边界仅需 133 个触发器（含 CSA 压缩总线、高 13 位 `old_vd[31:19]` 与结果寄存器）。
     - **Stage 1**：注入全局偏置高段 `0xFFFC0000` 与 `old_vd[31:19]`，继续压缩至列高 2，最后由**唯一一条 29 位 Sklansky 并行前缀 CPA**（作用于第 3–31 列）完成最终求和。

### 1.2 关键差异：消除 14/15 条 CPA 进位链

| 结构 | 独立 CPA 链数 | 通用门级单元数 | 通用门级路径级数 | NanGate45 面积导向 (`µm²`) | NanGate45 NLDM 关键路径 (`ps`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `baseline_unit`（串行链） | 15 | 4,262 | 62 | 4,173.54 | 1,829.62（`&nf`） |
| `vdot_unit`（单拍平衡树） | 15 | 4,192 | 45 | 4,248.29 | 1,300.11（`&nf`） |
| `vdot_unit_pipe2`（朴素两级流水） | 15 | 4,469 | 31 | 5,023.94 | 1,016.66（`&nf`） |
| `vdot_unit_csa_pipe2`（纯 `vdot.vv` 两级融合 CSA，104 FFs） | **1** | **3,340** | **18** | **3,892.91** | **963.69**（1.04 GHz） |
| **`vdot_acc_csa_pipe2`（V1 8-term 融合，133 FFs）** | **1** | **3,623** | **18** | **4,271.96** | **1,195.66**（836 MHz） |
| **`vdot16_acc_csa_pipe2`（`VIMacU.scala` V2 终版，109 FFs）** | **1** | — | — | **7,786.62 (`&nf`) / 6,604.25 (`FA_X1`)** | **1,066.25**（937.9 MHz） |

结构收益清晰：**把 15 条进位传播链压成 1 条**，同时通过 TDM（按信号到达深度排序的 Dadda 压缩）对齐到达时间，使通用门级路径深度从 62 级降至 **18 级（−71.0%）**。统一复跑流程下，纯 `vdot` 与融合累加版本的 NanGate45 NLDM 估算延迟分别为 **963.69 ps** 和 **1,195.66 ps**；后者面积为 **4,271.96 µm²**，比纯点积两级 CSA 高 **9.7%**。该估算不包含布线寄生与时钟不确定度。`VIMacU.scala` 实施双向操作数门控：非点积周期冻结 `vdot` CSA 输入，点积周期门控 `VIMac64b` 的 `fire` 信号。

---

## 2. 为什么旁路 MGU，而不是修改 MGU

### 2.1 接入方式对比

`VIMacU` 原有写回路径是 `mgu.io.out.vd`（逐元素写回）。接入 `vdot.vv` 与 `vdotacc.vv` 有两条路：

- **方案 A：改 MGU 内部逻辑**，让它在遇到 `vdot` 类指令时输出归约结果。
- **方案 B（本项目采用）：在 `VIMacU` 外壳用 Mux 旁路**（`rtl/src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala:318-342`）：

```scala
private val outIsVDot = VDotType.isVDot(outCtrl.fuOpType)
private val outVDotLmulLegal = (outVecCtrl.vlmul === VLmul.m1) || (outVecCtrl.vlmul === VLmul.mf2)
private val outVDotIllegal = (outVecCtrl.vsew =/= VSew.e8) || !outVDotLmulLegal || (outVl < 8.U)

io.out.bits.res.data := Mux(outIsVDot, vdotResult, mgu.io.out.vd)

io.out.bits.res.vxsat.get := Mux(outIsVDot, false.B,
  (outVxsat & mgu.io.out.active).orR)

io.out.bits.ctrl.exceptionVec.get(ExceptionNO.illegalInstr) := Mux(
  outIsVDot, outVDotIllegal, mgu.io.out.illegal)
```

### 2.2 取舍理由与完整性保障

| 维度 | 方案 A（改 MGU） | 方案 B（外壳旁路） |
| --- | --- | --- |
| 对上游代码的侵入 | 大，需改 MGU 内部状态机 | 小，仅新增 Mux 与旁路检查 |
| 回归风险 | 高，MGU 是 `vmul`/`vmacc` 等指令公共路径 | 低，`outIsVDot=false` 时原路径零行为变化 |
| 可回退性 | 差 | 好，删除旁路逻辑即恢复 |
| 面积与验证代价 | 复用部分 MGU 逻辑，但验证耦合深 | 独立 CSA 数据通路（45nm 面积仅 4,271.96 µm²），可单独做形式化证明 |

### 2.3 `FuOpType` 编码与译码源操作数控制

`rtl/src/main/scala/xiangshan/backend/decode/VDotType.scala` 定义了两个编码：

- `VDotType.vdot = BitPat("b011100000")`（`funct7=0x01`）
- `VDotType.vdotacc = BitPat("b011100001")`（`funct7=0x03`）

`VimacType` 的字段布局为 `[8:7] pad`、`[6] vs2 signed`、`[5] vs1 signed`、`[4] old vd signed`、`[3] widen`、`[2:0] opcode`。高位 `pad = 01` 与所有标准 `VimacType` 完全正交，`VDotType.isVDot(fuOpType)` 通过 `fuOpType(8, 1) === "b01110000".U(8.W)` 统一识别两条指令，无需改动 `FuConfig` 分派表。

在 `VecDecoder.scala:195-198` 中：
- `VDOT_VV` 配置 `src3 = SrcType.X`（不读旧目的寄存器，避免虚假写后读依赖）；
- `VDOTACC_VV` 配置 `src3 = SrcType.vp`（强制读取 `old_vd` 参与乱序重命名与唤醒，保证 `vdotacc.vv` 累加链的 RAW 依赖正确性）。

同时，合法性检查在**译码阶段**（`DecodeUnit`/`VecDecoder` 捕获 `VS == Off`、`vill == 1`、`vm == 0`、`isCustomVDot && vstart != 0` 与 `LMUL > m1` 寄存器组未对齐，上报 `mtval = instr`）与**执行写回阶段**（`VIMacU` 捕获 `SEW != e8`、非法 `LMUL`、`vl < 8/16`，上报 `mtval = 0`）严格分层，与 `sim/NEMU_PHASE3_VDOT_FINAL.patch` 逐项对齐，并通过 `tests/exceptions_and_spec/` 的 **124 组**异常与乱序分支投机冲刷测试验证。

---

## 3. 扩展路径

### 3.1 扩展到 SEW=16

当前实现固定按 `8*m+7, 8*m` 切片（`vdotTerms = 8`）。若扩展至 `SEW=16`：

| 位置 | 当前（`SEW=8`） | `SEW=16` 扩展 |
| --- | --- | --- |
| 源切片 | `8*m+7, 8*m` | `16*m+15, 16*m` |
| 乘积项数 | 8 | 8（`VLEN=128` 全用）或 4 |
| Baugh-Wooley 阵列 | 8 个 8×8 阵列 | 8 个 16×16 阵列 |
| 最终位宽 | 19 位累加 → 32 位输出 | 35 位求和 → 需决定饱和/截断到 32 位或扩至 64 位 |
| `outVDotIllegal` | `vsew =/= VSew.e8` | `vsew =/= VSew.e8 && vsew =/= VSew.e16` |

**核心难点在规格定义**：`int16 × int16` 的 8 项求和需要 35 位才能无溢出容纳极值，超出了 32 位结果槽位。这属于架构语义取舍而非硬件难点。

### 3.2 项数参数化（当前 `vdotTerms = 8`）

当前 `VIMacU.scala:91-92` 已抽出 `vdotTerms = 8` 与 `vdotClearWidth = dataWidth - 32`，但 Stage 0/1 的 Dadda 列高序列 `Seq(63, 42, 28, 19, 13, 9, 6)` 与偏置常量 `0xFFFC0800` 针对 8 项 8×8 乘法定制。若需支持 4 项或 16 项变体，可由 Scala 生成器按 `terms` 自动计算各列初始高度、Dadda 目标序列与全局符号偏置常量。

### 3.3 VLEN=256 / 512

由于语义固定取低 8 个元素，更高 `VLEN` 对计算阵列零影响：`VIMacU.scala:92` 已使用 `private val vdotClearWidth = dataWidth - 32`（`VLEN=128` 时清零 96 位，`VLEN=256` 时自动变为 224 位），Baugh-Wooley + CSA + 29 位 Sklansky CPA 无需任何结构修改。

### 3.4 扩展到其他向量归约/融合指令

`vdotacc.vv` 本身即证明了该接入模式的可扩展性：在 `VecDecoder` 中按需设置 `src3`（`SrcType.X` 或 `SrcType.vp`），并在 `VIMacU` 的 CSA 压缩树中注入额外操作数，无需新增功能单元分派表或修改 MGU。相同模式可直接复用于 `vdotu.vv`（无符号点积）、`vdotsu.vv`（混合符号点积）或 `vsum.vv` 等多输入单输出归约指令。

---

## 4. 当前边界与工程说明

1. **架构契约严格限定**：`SEW=e8`、`vm=1`、`vstart=0`、`LMUL ∈ {m1, mf2}, vl ≥ 8`（8-term）或 `LMUL == m1, vl ≥ 16`（16-term）；超出契约的组合均触发精确异常（已由 `tests/exceptions_and_spec/` **124 组**用例与 `NEMU_PHASE3_VDOT_FINAL.patch` 联合验证）。
2. **形式化与百万周期仿真验证范围**：V1 7 变体与 V2 `vdot16_acc_csa_pipe2` 已通过 8 变体 1,000,000 周期 Verilator 联合仿真（`VERILATOR_1M_ALL_PASS`）、Icarus Verilog 回归（`1031 + 4014` 组 `FAIL=0`）、V1 5 项证明 + V2 5-Proof（`FORMAL_VDOT16_V2_PROVED=PASS`）及 Chisel-SV 全空间等价验证（`CHISEL_VDOT_EQUIV=PASS`）。
3. **45nm 工艺综合口径**：`docs/synthesis/SYNTHESIS_ANALYSIS.md` 与 `SYNTHESIS_V2_ABLATION.md` 给出了 NanGate45 双轨（`&nf` 与 `FA_X1` 映射）面积与 ABC NLDM `stime -p` 静态时序（`WireLoad = "none"`，不含后端布线寄生与时钟不确定度）。
4. **软件端 GEMV、Tiny-LLM 与 `Stories260K` 终版实测**：`16×64` INT8 GEMV 6 档实测 `vdot16acc` 均值 **`127.67` 拍**（`4.25×` vs 强宽归约 RVV `542.67` 拍、`4.99×` vs 分块、`10.55×` vs 朴素）；2 层 Tiny-LLM 同构建 4 后端实测 `vdotacc` 达 **`76,315` 拍**（`3.62×` vs RVV `276,070` 拍、`15.20×` vs Scalar）；真实预训练模型 `Stories260K` 36 投影香山 RTL 实测 `VDOT16ACC` 达 **`40,429` 拍**（`4.37×` vs `RVV_WIDE` `176,707` 拍），全套 27/27 DiffTest 零误差通过。

---

## 5. 小结

| 设计点 | 取舍 | 收益 | 代价 |
| --- | --- | --- | --- |
| 融合 Baugh-Wooley + TDM Dadda CSA vs 独立乘法/树 | 选两级融合 CSA + 单 29 位 Sklansky CPA | 逻辑深度 18 级 vs 62 级（**−71.0%**）；融合累加版本 NLDM 估算为 1,195.66 ps vs 1,829.62 ps 基线 | Dadda 压缩序列与全局偏置针对 8 项定制 |
| 外壳旁路 vs 改 MGU | 选旁路 | 对 `vmul`/`vmacc` 等标准指令零影响，可独立形式化证明 | 新增独立数据通路（45nm 面积 4,271.96 µm²） |
| 高位特征位 + `src3` 显式区分 | `VDotType.vdot`（`SrcType.X`）/ `vdotacc`（`SrcType.vp`） | 不动 `FuConfig` 分派表，同时保证 `vdotacc` OoO RAW 依赖 | 占用 `VimacType` 高位 `pad = 01` |
| 译码/执行分层合法性检查 | 译码查对齐/`vm`/`vstart`/`vill`，执行查 `SEW`/`LMUL`/`vl` | 与 RVV 1.0 及 NEMU 精确异常模型 100% 对齐 | 非 `e8` 或 `vl < 8` 场景触发 `EX_II` |
| 仅支持 `SEW=8` | 限于 32 位结果槽位规格 | 避免 `SEW=16` 35 位求和溢出语义分歧 | 暂不覆盖 16 位点积场景 |
