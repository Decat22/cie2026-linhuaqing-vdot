# DCIE2026 总决赛答辩 PPT 提纲（18 页）与评委 12 问高分应答手册

## 第一部分：18 页总决赛答辩 PPT 结构与核心内容

| 页码 | 页面主题 | 核心视觉元素与数据亮点 |
| :---: | --- | --- |
| 1 | 封面页 | 题目、香山社区赛道、团队信息与核心指标徽章（`16-term 融合点积` · `1,080 ps` · `形式化闭环`） |
| 2 | 赛题背景与边缘 LLM 痛点 | Batch=1 LLM 解码中 GEMV 占比 >95%；传统 RVV `vwmul+vwredsum` 归约墙与 `vsetvli` 切换墙 |
| 3 | 阶段一：香山环境部署与 `vadd.vv` 波形解析 | 团队标识、IP 与 `HIT GOOD TRAP`；阐明 128-bit 单 uop 执行与 64-bit CommitTrace 截断机理 |
| 4 | ISA 演进路线：`vdot` → `vdotacc` → `vdot16acc` | 对比 `vdot`（SEW 切换墙）→ `vdotacc`（28.3% `vslidedown` 滑移税）→ `vdot16acc`（128b 零滑移） |
| 5 | 指令编码与动态合法性契约 | `custom-0` 四指令编码表（`0x01/0x03/0x05/0x07`）、`LMUL` 边界、分层 `mtval` 精确异常语义 |
| 6 | 乱序后端深水区修复（核心亮点） | `DecodeUnit` `vmaInsts` 修复 `ta+vlmax` 清零 `old_vd` 陷阱；62+ 组异常与分支投机冲刷零污损 |
| 7 | `VIMacU` 融合微架构设计（配图） | 嵌入 `docs/figures/vimacu_vdot16_datapath.svg`：Baugh-Wooley + `0xFFF81000` + `Cut@4` + `17b CPA + 12b 进位选择` |
| 8 | 为什么采用 Wrapper 级复用而非侵入 `VIMac64b` | 定量对比三种复用方案：保护标准 `vmacc` 零时序劣化与 `YunSuan` 验证边界，双向操作数隔离降漏电 |
| 9 | NanGate 45nm PPA 消融与定量功耗（配图） | 嵌入 `docs/figures/ppa_pareto_nangate45.svg`：`1,080.44 ps`（反超 8-term 115 ps）、`112 FFs`、`9.372 pJ/dot8` |
| 10 | 数学形式化等价与百万周期联合验证 | 8-term 5 项定理 + 16-term 3 项分解证明（SAT + DAG + ABC CEC）；Verilator `1,000,000` 周期零误差 |
| 11 | 终版香山 RTL 协同仿真与执行波形 | 终版 `VIMacU` 两拍流水信号（`vdotS1Bus` / `vdotAccHiS1` / `vdotSum32S2`）波形图 + NEMU DiffTest |
| 12 | 公平性声明与微基准延迟剖析 | `VialuFix` 1 拍 + `rdcycle` 17 拍剖析；`Probe A–E`（含 `vdotacc`/`vdot16acc` RAW 链）实测加速比 |
| 13 | 16×64 INT8 GEMV 6 档公平对决 | 对比同构最强标准 RVV（`vl4re8 + m4/m8` 无循环展开）与 `vdot16acc` 零滑移内核（`> 3.0×`） |
| 14 | 2 层 INT8 Tiny-LLM 端到端优化 | `RVV_QK=1` 公平打分 + `cie_project64_quant_v16` 寄存器量化融合 + `.balign 64` 消除 16% 布局抖动 |
| 15 | 真实预训练模型 `Stories260K` 量化消融 | 512 步 `97.85% → 98.83%` 一致率、`W_down` SwiGLU 离群值定位、36 投影香山 RTL DiffTest 回放 |
| 16 | 负向实验与科研诚信反思 | 诚实汇报 `LMUL>1` 滑移、K/V 融合、ResNorm 循环融合三项负收益实验及原因归因 |
| 17 | 与学术前沿及开源方案对比 | 对比 `Zvqdotq`（Batch=1 尾归约痛点 vs `vdot16acc` 零尾归约）、`rvv-gemm`、`llama2.c` |
| 18 | 总结、开源交付与致谢 | 完整可复现脚本、补丁、形式化与全量回归清单 |

---

## 第二部分：评委尖锐质询高分应答要点（核心 6 问速查）

1. **Q1（微架构概念）**：`emu` 是 Chisel 编译的周期精确仿真器；`Probe A = 49` 拍是 `VialuFix` 1 拍旁路 + `rdcycle`（`noSpec+blockBack`）17 拍 ROB 排空开销；昆明湖 V2 向量通路全宽 128-bit，提交日志为 64-bit `uint64_t` 截断显示。
2. **Q2（`DecodeUnit` `vmaInsts`）**：非 `vmaInsts` 在 `ta && vl==vlmax` 时会清零 `src3` 消除假依赖；将 `VDOTACC_VV`/`VDOT16ACC_VV` 加入 `vmaInsts` 强制保留 `old_vd` 物理寄存器重命名依赖。
3. **Q3（硬件复用）**：100% 复用 `VIMacU` 3R1W VRF 端口、发射唤醒、写回与异常总线；独立 CSA 保护标准 `VIMac64b` 零时序劣化，且以 `9.372 pJ/dot8` 达成更优能效。
4. **Q4（为什么升级 16-term `vdot16acc`）**：8-term 在 `VLEN=128` 产生 28.3% `vslidedown.vi` 滑移税争抢 `VFEX0`；16-term 共享 `0xFFF81000` 偏置零 Mux 切换，关键路径经 `Cut@4` + 分段 CPA 反而从 `1,195.66 ps` 降至 `1,080.44 ps`。
5. **Q5（形式化证明方法）**：采用“8×8 Baugh-Wooley SAT + 静态 DAG 位权守恒归纳 + 17b CPA + 12b 进位选择 ABC CEC”数学分解证明，避免平展乘法树 SAT 爆炸。
6. **Q6（RVV 基线公平性）**：`gemv` 新增对称 `vl4re8 + m4/m8` 无循环展开最强 RVV 基线；`tiny_llm` 默认开启 `RVV_QK=1` 同构四头预载打分；全汇编入口 `.balign 64` 消除 I-Cache 边界抖动。
