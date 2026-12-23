# DCIE2026 总决赛答辩 PPT 提纲（18 页）与评委 12 问高分应答手册

## 第一部分：18 页总决赛答辩 PPT 结构与核心内容

| 页码 | 页面主题 | 核心视觉元素与数据亮点 |
| :---: | --- | --- |
| 1 | 封面页 | 题目、香山社区赛道、团队信息与核心指标徽章（`16-term 融合点积` · `1,066 ps` · `形式化闭环`） |
| 2 | 赛题背景与边缘 LLM 痛点 | Batch=1 LLM 解码中 GEMV 占比 >95%；传统 RVV `vwmul+vwredsum` 归约墙与 `vsetvli` 切换墙 |
| 3 | 阶段一：香山环境部署与 `vadd.vv` 波形解析 | 团队标识、IP 与 `HIT GOOD TRAP`；阐明 128-bit 单 uop 执行与 64-bit CommitTrace 截断机理 |
| 4 | ISA 演进路线：`vdot` → `vdotacc` → `vdot16acc` | 对比 `vdot`（SEW 切换墙）→ `vdotacc`（28.3% `vslidedown` 滑移税）→ `vdot16acc`（128b 零滑移） |
| 5 | 指令编码与动态合法性契约 | `custom-0` 四指令编码表（`0x01/0x03/0x05/0x07`）、`LMUL` 边界、分层 `mtval` 精确异常语义 |
| 6 | 乱序后端深水区修复（核心亮点） | `DecodeUnit` `vmaInsts` 修复 `ta+vlmax` 清零 `old_vd` 陷阱 + 显式 `vstart≠0` 拦截；**124 组**异常与投机冲刷零污损 |
| 7 | `VIMacU` 融合微架构设计（配图） | 嵌入 `docs/figures/vimacu_vdot16_datapath.svg`：Baugh-Wooley + `0xFFF81000` + `Cut@4` + **16b 4 级 Sklansky CPA + 12b 晚进位预选** |
| 8 | 为什么采用 Wrapper 级复用而非侵入 `VIMac64b` | 保护标准 `vmacc` 零时序劣化与 `YunSuan` 验证边界，双向操作数隔离与 `Mgu` 写回门控降动态功耗 |
| 9 | NanGate 45nm 双轨 PPA 与定量功耗（配图） | 嵌入 `docs/figures/ppa_pareto_nangate45.svg`：**`1,066.25 ps` (`937.9 MHz`)**、**`109 FFs`**、`FA_X1` 面积 **`6,604.25 µm²`**、**`2.1208 pJ/dot8`** |
| 10 | 数学形式化等价与百万周期联合验证 | V1 5 项定理 + **V2 5-Proof（SAT + 真 DAG 守恒 + 16b CPA + 16-lane/8-term + 3-cycle 流水）** + **Chisel-SV CEC**；Verilator `1,000,000` 周期零误差 |
| 11 | 终版香山 RTL 协同仿真与 27/27 全量回归 | 27 套 DiffTest 全通过：4 指令×256 组随机回归、124 组异常回归、64B 对齐与微基准探针 |
| 12 | 公平性声明与微基准延迟剖析 | `VialuFix` 1 拍 + `rdcycle` 17 拍剖析；`vdot`/`vdot16` `6.03` 拍（`3.60×`）、`vdotacc`/`vdot16acc` `4.53` 拍 |
| 13 | 16×64 INT8 GEMV 6 档公平对决 | 对比同构最强 RVV `RVV_WIDE`（`542.67` 拍）与 `vdot16acc` 交错打包内核（**`127.67` 拍，`4.25×` vs `RVV_WIDE`、`4.99×` vs 分块、`10.55×` vs 朴素**） |
| 14 | 2 层 INT8 Tiny-LLM 同构建端到端优化（配图） | 嵌入 `docs/figures/perf_comparison.svg`：同一镜像配对 `276,070 → 76,315` 拍（**`3.62×` vs RVV、`15.20×` vs Scalar**，零除法+去 CSR+守卫预取） |
| 15 | 真实预训练模型 `Stories260K` 量化与 RTL 实测 | 512 步 `97.85% → 98.83%` 一致率 + **36 投影香山 RTL 实测 `176,707 → 40,429` 拍（`4.37×` vs `RVV_WIDE`）** |
| 16 | 负向实验与科研诚信反思 | 诚实汇报 `LMUL>1` 滑移、K/V 融合、`ResNorm` 循环融合三项负收益实验及根因归因 |
| 17 | 与学术前沿及开源方案对比 | 对比 `Zvqdotq`（Batch=1 尾归约痛点 vs `vdot16acc` 零尾归约）、`rvv-gemm`、`llama2.c` |
| 18 | 总结、开源交付与致谢 | 完整可复现脚本、补丁、形式化与 27/27 全量回归清单 |

---

## 第二部分：评委尖锐质询高分应答要点（核心 12 问速查）

1. **Q1（微架构概念）**：`emu` 是 Chisel 编译的周期精确仿真器；`Probe A = 49` 拍是 `VialuFix` 1 拍旁路 + `rdcycle`（`noSpec+blockBack`）17 拍 ROB 排空开销；昆明湖 V2 向量通路全宽 128-bit，提交日志为 64-bit `uint64_t` 截断显示。
2. **Q2（`DecodeUnit` `vmaInsts` 与 `vstart`）**：非 `vmaInsts` 在 `ta && vl==vlmax` 时会清零 `src3` 消除假依赖；将 `VDOTACC_VV`/`VDOT16ACC_VV` 加入 `vmaInsts` 强制保留 `old_vd` 物理寄存器重命名依赖，并显式拦截 `isCustomVDot && vstart != 0` 与 NEMU 100% 对齐。
3. **Q3（硬件复用）**：100% 复用 `VIMacU` 3R1W VRF 端口、发射唤醒、写回与异常总线；独立 CSA 保护标准 `VIMac64b` 零时序劣化，且以 `2.1208 pJ/dot8`（`FA_X1` 口径）达成更优能效。
4. **Q4（为什么升级 16-term `vdot16acc`）**：8-term 在 `VLEN=128` 产生 28.3% `vslidedown.vi` 滑移税争抢 `VFEX0`；16-term 共享 `0xFFF81000` 偏置零 Mux 切换，经 `Cut@4` + 16b 4 级 Sklansky CPA + 晚进位 Mux 重排，关键路径从 `1,195.66 ps` 降至 `1,066.25 ps`，FF 从 `133` 降至 `109`。
5. **Q5（形式化证明方法）**：采用“8×8 Baugh-Wooley SAT + 静态 DAG 位权守恒归纳（含负向变异自检）+ 16b CPA + 12b 进位选择 ABC CEC + 16-lane/8-term 兼容 + 3-cycle 流水保持 CEC”分解证明，并新增 **Chisel `VIMacU_chisel.sv` ↔ `vdot16_acc_csa_pipe2.v` 全空间等价证明**。
6. **Q6（RVV 基线公平性）**：`gemv` 新增对称 `vl4re8 + m4/m8` 无循环展开最强 RVV 基线；`tiny_llm` 同构建配对（仅差 1 字节 selector）且默认开启 `RVV_QK=1`；`stories` 同构对比 `RVV_WIDE`；全汇编入口 `.balign 64` 消除 I-Cache 边界抖动。
7. **Q7（合成权重 Tiny-LLM vs 真实预训练模型精度）**：明确区分“**计算正确性与端到端基准**（Tiny-LLM，四后端 16,384 logits 零误差，`3.62×`）”与“**真实模型量化精度验证**（开源预训练 `Stories260K`，512 步 Teacher-Forcing 一致率 `97.85% → 98.83%`，前 128 步 `100%` 一致，36 投影香山 RTL 实测 **`4.37×`**）”。
8. **Q8（独立模块综合与 `FA_X1` 双轨口径）**：NanGate45 为独立模块同口径消融（`WireLoad=none`）；默认 `&nf` 忽略多输出单元将 1,008 个 FA 打散为离散门致面积虚高至 `7,786.62 µm²`，启用 `extract_fa` 映射 `FA_X1`/`HA_X1` 后真实标准单元面积降至 **`6,604.25 µm²`**，并用 `&nf` 保守报告 `1,066.25 ps` 关键路径（因 `extract_fa` 下 ABC 将 `FA_X1` 视作黑盒会低估延迟）。
9. **Q9（一阶物理功耗模型口径）**：`POWER_ANALYSIS.md` 基于 `Nangate45_typ.lib` 漏电表与输入引脚电容（已修正仅统计 `direction: input` 电容），在 `α_comb = 0.25 [0.20, 0.35], α_CK = 1` 下做同口径横向比较，而非门级 VCD 实测功耗；非 `vdot` 周期通过双向操作数隔离与 `RegEnable` 抑制阵列翻转。
10. **Q10（与 RVV 1.0 标准扩展 `Zvqdotq` 对比）**：`Zvqdotq` 为 4-element-per-32b-lane 逐槽累加（适合大 Batch GEMM），在边缘 **Batch=1 自回归解码 GEMV** 中仍需在循环尾对 4 个 32-bit 槽做水平归约；`vdot16acc.vv` 单指令完成 16 路跨 lane 归约与 `vd[31:0]` 累加，零尾归约、零 `vslidedown`、零 `vsetvli` 切换。
11. **Q11（高 96 位清零与 `vl < 16` 抛异常取舍）**：写回清零 `vd[127:32] = 0` 使非累加指令无需读 `old_vd`（`src3=X`），消除乱序假依赖与残留脏数据；`vl < 8/16` 触发精确异常并将尾部交由软件自动回退到 8-term `vdotacc` 或标量循环，零硬件尾掩码面积代价。
12. **Q12（`UopSplitType.VEC_VVV` 在非法 `LMUL > m1` 时的行为）**：虽然译码期拆出多条 uop，但 ROB 严格按序提交并在第 0 条 uop 触发 `EX_II` 时冲刷全部后续 uop，架构寄存器状态 100% 精确（已通过 124 组异常与投机冲刷测试验证）。
