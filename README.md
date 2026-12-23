# DCIE2026 · 香山昆明湖 V2 向量点积指令

[2026 CIE 全国 RISC-V 高水平创新及应用大赛 · 香山社区赛道](https://rv.cie.org.cn/direction?id=8)

面向边缘端大语言模型推理，在香山昆明湖 V2 的向量乘加单元（`VIMacU`）中扩展 `vdot.vv` 与 `vdotacc.vv` 两条自定义指令，单条指令完成 8 对有符号 INT8 元素的乘法与归约（`vdotacc.vv` 同步完成 32 位 `old_vd[31:0]` 模 $2^{32}$ 累加）。项目以标准 RVV 指令序列为基线，通过 NEMU 与 RTL 差分测试、百万周期 Verilator 仿真与 5 项 Yosys/ABC 数学形式化证明验证正确性，并在延迟、吞吐、边缘 LLM GEMV 与 45nm 工艺库综合上完成量化评估。

## 赛题要求与评分

| 阶段 | 交付要求 | 工程入口 | 完整性分值 |
| --- | --- | --- | ---: |
| 一 · 环境部署 | 输出团队标识与 IP，保留操作日志，结合波形说明向量加法的执行过程 | [Hello](sw/hello/) · [向量加法](sw/vadd/) · [波形分析](docs/vadd_execution_walkthrough.md) | 15 |
| 二 · 指令实现 | 说明指令语义、微架构与数据通路，提交 RTL，验证正数、负数及边界输入 | [Chisel 源码](rtl/src/main/scala/xiangshan/backend/) · [功能测试](sw/vdot/) | 20 |
| 三 · 验证与优化 | 扩展 NEMU，验证与 RTL 的一致性，实现等价 RVV 基线并分析延迟加速比 | [NEMU 补丁](sim/NEMU_PHASE3_VDOT_FINAL.patch) · [基线](tests/baseline/) · [延迟分析](docs/latency_analysis.md) | 25 |

其余 40 分包括可行性 20 分、探索性 10 分、创新性 10 分。评审关注向量单元复用、用例覆盖、协同仿真原理、延迟分析，以及数据通路优化与[扩展能力](docs/vdot_design_tradeoffs_and_extensibility.md)。

## 指令、微架构与验证

在 `VLEN=128`、`SEW=8`、`LMUL ∈ {m1, mf2}`、`vl ≥ 8`（且 `vm=1`、`vstart=0`、`!vill`、`VS ≠ Off`）条件下，第一代两条指令取 `vs1` 与 `vs2` 的低 8 个有符号 INT8 元素相乘并求和（`dot8`），写入 `vd[31:0]` 并将高 96 位 `vd[127:32]` 清零。最终 GEMV 还加入兼容编码的 16 项 `vdot16.vv` / `vdot16acc.vv`，一次消费完整 128 位操作数并保持相同的 32 位写回语义：

- `vdot.vv`（`funct7=0x01`，如 `vdot.vv v10, v8, v9` 编码为 `0x0294050B`）：`vd[31:0] = dot8`
- `vdotacc.vv`（`funct7=0x03`，如 `vdotacc.vv v10, v8, v9` 编码为 `0x0694050B`）：`vd[31:0] = (old_vd[31:0] + dot8) mod 2^32`

在微架构上，[`VIMacU.scala`](rtl/src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala)（与 [`vdot_acc_csa_pipe2.v`](docs/synthesis/vdot_acc_csa_pipe2.v) 严格结构同构）采用 **2 级流水融合 Baugh-Wooley + 延时平衡（TDM）Dadda 进位保留树（CSA）+ 全局偏置 `0xFFFC0800` + 单条 29 位 Sklansky 并行前缀加法器（CPA）**（133 个触发器、18 级通用逻辑深度），将 8 路乘法与 32 位 `old_vd` 累加融合为单条进位传播链，在 `CertainLatency(2)` 内完成。

- **功能与边界测试**：[基础边界测试](sw/vdot/) 覆盖正数、负数、极值（`8 × (-128) × (-128) = 131072`）、混合符号和高半区干扰；[软件内联头文件](sw/include/xs_vdot.h) 提供 `vdot.vv` / `vdotacc.vv` 封装与向量点积内核。
- **异常与投机冲刷测试**：[68 组异常与乱序恢复测试](tests/exceptions_and_spec/)（含 `SEW`/`LMUL`/寄存器组未对齐/`vl < 8`/`vstart ≠ 0`/`vill = 1`/`vm = 0`、异常后恢复、$2^{32}$ 回绕及分支误预测投机冲刷）与 [非法 e16 用例](tests/illegal_e16/)。
- **协同仿真与端到端负载**：NEMU 独立计算参考结果并通过 DiffTest 对照 RTL 提交状态；[6 档边缘 LLM GEMV](tests/gemv/) 与 [2 层 INT8 Llama Mini-LLM 自回归推理基准](tests/tiny_llm/)（固定种子生成 86,848 个 INT8 权重，四步生成包含 41,104 次 `dot8` 等价运算，四后端逐项核对 logits）已集成。

| 实测维度 | 标准 RVV 基线 | 自定义指令 | 加速比 / 收益 |
| --- | ---: | ---: | --- |
| [依赖链延迟](tests/results/STEP8A_LATENCY_RUN.log)（`vdot.vv`，周期/次） | 21.69 | 6.03 | **3.60×** |
| [独立运算稳态开销](tests/results/STEP7D_PERFORMANCE_SAMPLES.csv)（`vdot.vv`，周期/次） | 5.0117 | 1.0508 | **4.77×** |
| [16×64 INT8 GEMV](tests/results/STEP9_GEMV_SUMMARY.txt)（朴素 / 分块 RVV / `vdot16acc`，周期） | 1340.33 / 637.00 | 128.00 | **10.47× / 4.98×** |
| [Tiny-LLM 四步生成](tests/results/model/variants/scalar_tile4_pair.txt)（标准 RVV / 融合累加，周期） | 226,409 | 136,772 | **1.66×** |
| [45nm PPA（纯 `vdot.vv`：`vdot_unit_csa_pipe2`）](docs/synthesis/SYNTHESIS_ANALYSIS.md)（104 FFs，NanGate45 NLDM） | 4,173.54 µm² / 1,829.62 ps | 3,892.91 µm² / 963.69 ps | **估算延迟 −47.3%，面积 −6.7%** |
| [45nm PPA（`vdot+vdotacc`：`vdot_acc_csa_pipe2`）](docs/synthesis/SYNTHESIS_ANALYSIS.md)（133 FFs，3,437 单元 / 18 级） | 4,173.54 µm² / 1,829.62 ps | 4,271.96 µm² / 1,195.66 ps | **估算延迟 −34.6%，面积 +2.4%** |

当前默认 `vdot16acc` 内核将四行点积交错执行，在每行的最后一次累加后预取下一组权重，再将八个结果压入相邻的两个向量寄存器写回。[三次实测](tests/results/gemv_v16/pack.log)均为 128 周期，相对未预取的 143.67 周期下降 10.9%。六个后端均为零误差，完整对比见 [Step 9 汇总](tests/results/STEP9_GEMV_SUMMARY.txt)。

[整模型配对实验](docs/model_optimization.md)中，两组构建均生成 14、31、6、29，四个后端均通过 DiffTest。上表取自第一组。第二组开启标量四行展开后，标准 RVV 和融合累加分别为 262,839 和 139,589 周期（1.88×）。重新链接会影响代码布局，两组分别比较。计时涵盖四步前向传播、KV 缓存更新和贪心选择，不含初始化和结果检查。固定种子模型用于验证整数运算一致性，未测量预训练模型精度。

[调度实验与复现方法](docs/gemv_optimization.md)记录了两轮各七组方案。三个输入种子下，原双行和最终四行融合内核的 18 次配对测量均从 405 降至 276 周期。四档基准和配对测量的输入及调用顺序不同。

基线延迟含向量配置、清零和归约反馈。依赖链还经过写回、旁路和发射环节，因此与[功能单元内部的 2 周期延迟](tests/results/vdot_official8_wave_evidence.txt)口径不同。硬件与系统级验证已闭环：

- **256 组全系统 XiangShan×NEMU 随机差分回归**：[`STEP8B_RANDOM_SUMMARY.txt`](tests/results/STEP8B_RANDOM_SUMMARY.txt)（100% 通过）。
- **7 变体 1,000,000 周期 Verilator 联合仿真**：[`run_verilator.sh`](docs/synthesis/run_verilator.sh)（覆盖全部 7 个硬件变体，含流式与门控保持核对，`VERILATOR_1M_ALL_PASS`）。
- **7 变体 Icarus Verilog 功能回归**：[`tb_vdot_units.v`](docs/synthesis/tb_vdot_units.v)（`PASS=1031 FAIL=0`）。
- **5 项 Yosys + ABC 数学形式化等价证明**：[`run_formal.sh`](docs/synthesis/run_formal.sh) / [`FORMAL_EQUIV_RESULT.txt`](docs/synthesis/FORMAL_EQUIV_RESULT.txt)（`ALL_5_THEOREMS_PROVED_100_PERCENT_BIT_EXACT`）。

## 构建与运行

在仓库根目录可直接运行本地分析、测试向量生成与全套硬件 EDA 验证（无需 Linux 仿真器）：

```bash
bash scripts/run.sh report
bash scripts/run.sh cases 256 20261127 > /tmp/random_cases.h
bash scripts/run.sh verilator   # 7 变体 1,000,000 周期 Verilator 联合验证
bash scripts/run.sh formal      # 5 项 Yosys/ABC 数学形式化证明
bash scripts/run.sh iverilog    # 7 变体 Icarus Verilog 1,031 组回归
bash scripts/run.sh synth       # Verilator + NanGate45 7 变体综合 + Formal
```

完整全系统仿真依赖 Linux、[xs-env](https://github.com/OpenXiangShan/xs-env)、nexus-am、RISC-V GNU 工具链和支持 RVV 的 NEMU。仓库提供香山改动文件及补丁。以下命令适用于已配置的干净基线，香山版本为 `16ae9ddcd`，NEMU 版本为 `53bcb5686`。已集成补丁的环境可直接运行测试。

```bash
source ~/xs-env/env.sh
export XIANG_SHAN_HOME="${NOOP_HOME:-$HOME/xs-env/XiangShan}"
git -C "$XIANG_SHAN_HOME" apply "$PWD/rtl/baseline_to_official8.patch"
git -C "$NEMU_HOME" apply "$PWD/sim/NEMU_PHASE3_VDOT_FINAL.patch"
make -C "$NEMU_HOME" -j"$(nproc)"
make -C "$XIANG_SHAN_HOME" emu -j"$(nproc)"
```

一键运行 Linux 端全套核心回归与基准测试（含 `vdot`、`illegal_e16`、`exceptions_and_spec`、`baseline`、`benchmark`、`latency`、`random`、`gemv`，加设 `RUN_TINY_LLM=1` 同步运行 2 层 Llama Mini-LLM）：

```bash
bash scripts/run_all_linux.sh
RUN_TINY_LLM=1 bash scripts/run_all_linux.sh
```

也可按单项分步调用：

```bash
bash scripts/run.sh vdot                 # 编译默认边界用例
bash scripts/run.sh baseline             # 编译标准 RVV 基线
bash scripts/run.sh exceptions_and_spec  # 编译 68 组异常与投机冲刷测试
bash scripts/run.sh tiny_llm             # 编译 2 层 INT8 Llama Mini-LLM
bash scripts/run.sh latency              # 编译、仿真并计算延迟
bash scripts/run.sh random 256 20261127  # 随机差分测试
bash scripts/run.sh gemv                 # 边缘 LLM INT8 6 档 GEMV 对比测试
```

编译目标还包括 `hello`、`vadd`、`counter`、`benchmark` 和 `illegal_e16`。生成的镜像位于对应工作负载的 build 目录。延迟和随机测试的运行日志写入各自的测试目录，历史结果保存在 [tests/results](tests/results/)。

### Fedora 并行仿真和监视

在 Fedora 的仓库根目录执行 [sim_batch.py](scripts/sim_batch.py)。每批使用新的输出目录。任务名后的数字是预计整机周期，`--e-cps` 是能效核每秒仿真的周期数，可用相近负载的实测值估算。

```bash
python3 scripts/sim_batch.py --e-cps 360 /tmp/xs-run-01 \
  rvv:245000=/tmp/images/rvv.bin \
  gemv:181000=tests/gemv/build/cie2026-vdot-gemv-riscv64-xs.bin \
  vdotacc:110000=/tmp/images/vdotacc.bin
python3 scripts/sim_batch.py --wait --brief /tmp/xs-run-01
```

多个批次共用同一个临时进程池。进程池在队列清空后退出，等待期间由 Linux pidfd 和本地套接字唤醒。调度器按预计剩余周期把最长的四线程任务安排到性能核，按以下方式使用其余核心。

| 负载 | 0–3 性能核 | 4–7 能效核 | 8–11 能效核 |
| --- | --- | --- | --- |
| 一项长任务和八项短任务 | 1 个 `emu_t4` | 4 个 `emu` | 4 个 `emu` |
| 多项长任务和至少四项短任务 | 1 个 `emu_t4` | 1 个 `emu_t4` | 4 个 `emu` |
| 三项长任务 | 1 个 `emu_t4` | 1 个 `emu_t4` | 1 个 `emu_t4` |

`EMU_SINGLE` 默认为 `EMU_T4` 同目录的 `emu`。默认预计周期在 1 到 70,000 的任务可参加单核调度。用 `--single-max N` 或环境变量 `XS_SINGLE_MAX=N` 调整上限，设为 0 可只用四线程。缺少默认单线程程序、未估算周期或短任务凑不齐四项时，空闲整组使用四线程。未指定周期的任务按输入顺序排在有估值的任务之后。单线程进程一次只占一个核，四线程进程始终限定在一个同类核组内。

性能核是否空闲取决于进程的亲和性。屏障同步和访存等待都可能让瞬时利用率降低。任务退出或新批次到达时，调度器用 `taskset -acp` 迁移进程池内的任务。只剩单线程任务时，最多四项可以临时使用性能核，新的四线程任务到达后会归还性能核。12–13 核留给系统和辅助工作。

调度时会检查队列外的 `emu` 和 `emu_t4` 线程亲和性，按实际占用的核避让，变更记录为 `EXTERNAL`。全部核组占用时，队列阻塞到外部进程退出或收到新批次。外部进程保持原有绑核。运行中另行启动或迁移的外部任务会在下一次调度时被发现，已经运行的任务仍可能短时竞争。需要统一分配时，各批次都用 `sim_batch.py` 提交。

启动命令会阻塞至整批校验完成。另一终端可用 `--wait` 等待同一批次的文件锁，返回相同的退出码。这个阻塞路径只在批次结束时读取事件，适合脚本或远程监视，避免重复刷新状态。`batch.events` 保存启动、迁移和校验记录。每个任务的 `.exit` 记录进程退出码，`.verdict` 记录日志校验结果，任一失败都会使整批返回非零。

`--brief` 只输出每批通过数、退出码、首项启动到整批完成的耗时以及失败原因。可与提交命令、`--wait` 或 `--wait-all` 一起使用。需要人工观察时，本地可通过一条 SSH 连接查看 Fedora 的 `tests/results/sim-current`。全屏视图会跟随新批次，按 Ctrl+C 关闭视图不会停止仿真。

```bash
bash scripts/sim_tui.sh          # 全屏显示任务、PID、核组、运行时长和最近事件
bash scripts/sim_tui.sh --once   # 打印一次快照
bash scripts/sim_tui.sh --wait   # 阻塞至当前批次完成，输出事件和结果
bash scripts/sim_tui.sh --wait-all  # 等待调用时可见的所有批次
```

## 参考资料与提交

本仓库仅保留工程源码、补丁、测试与技术文档（答辩演示文稿、录屏视频及历史提交归档包保存在本地，不纳入代码仓库）。

- [官方赛题与评审要求](reference/官方赛题与评审要求.md)
- [作品提交流程指南](reference/作品提交流程指南.md)（按指南加密后同步至 [XiangShanLab](https://github.com/OpenXiangShan/XiangShanLab)）
