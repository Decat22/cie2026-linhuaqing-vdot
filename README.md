# DCIE2026 · 香山昆明湖 V2 向量点积指令

[2026 CIE 全国 RISC-V 高水平创新及应用大赛 · 香山社区赛道](https://rv.cie.org.cn/direction?id=8)

面向边缘端大语言模型推理，在香山昆明湖 V2 的向量乘加单元（`VIMacU`）中扩展 `vdot.vv`、`vdotacc.vv`、`vdot16.vv` 与 `vdot16acc.vv` 四条自定义指令，单条指令完成 8 对或 16 对有符号 INT8 元素的乘法与归约（`*acc.vv` 同步完成 32 位 `old_vd[31:0]` 模 $2^{32}$ 累加）。项目以标准 RVV 1.0 指令序列为基线，通过 NEMU 与 RTL 27/27 全套差分测试、百万周期 Verilator 仿真、V1/V2 数学形式化证明与 Chisel-SV 全空间等价验证，并在延迟、吞吐、边缘 LLM GEMV、Tiny-LLM 与真实预训练模型 `Stories260K` 上完成量化评估。

## 赛题要求与评分

| 阶段 | 交付要求 | 工程入口 | 完整性分值 |
| --- | --- | --- | ---: |
| 一 · 环境部署 | 输出团队标识与 IP，保留操作日志，结合波形说明向量加法的执行过程 | [Hello](sw/hello/) · [向量加法](sw/vadd/) · [波形分析](docs/vadd_execution_walkthrough.md) | 15 |
| 二 · 指令实现 | 说明指令语义、微架构与数据通路，提交 RTL，验证正数、负数及边界输入 | [Chisel 源码](rtl/src/main/scala/xiangshan/backend/) · [功能测试](sw/vdot/) | 20 |
| 三 · 验证与优化 | 扩展 NEMU，验证与 RTL 的一致性，实现等价 RVV 基线并分析延迟加速比 | [NEMU 补丁](sim/NEMU_PHASE3_VDOT_FINAL.patch) · [基线](tests/baseline/) · [延迟分析](docs/latency_analysis.md) | 25 |

其余 40 分包括可行性 20 分、探索性 10 分、创新性 10 分。评审关注向量单元复用、用例覆盖、协同仿真原理、延迟分析，以及数据通路优化与[扩展能力](docs/vdot_design_tradeoffs_and_extensibility.md)。

## 指令、微架构与验证

在 `VLEN=128`、`SEW=8`、`vm=1`、`vstart=0`、`!vill`、`VS ≠ Off` 条件下，四条指令均写入 `vd[31:0]` 并将高 96 位 `vd[127:32]` 清零（`DecodeUnit.scala` 显式拦截 `isCustomVDot && vstart ≠ 0` 并对累加指令注册 `vmaInsts`）：

- `vdot.vv`（`funct7=0x01`，`LMUL ∈ {m1, mf2}`、`vl ≥ 8`）：`vd[31:0] = dot8(vs1, vs2)`
- `vdotacc.vv`（`funct7=0x03`，`LMUL ∈ {m1, mf2}`、`vl ≥ 8`）：`vd[31:0] = (old_vd[31:0] + dot8) mod 2^32`
- `vdot16.vv`（`funct7=0x05`，`LMUL == m1`、`vl ≥ 16`）：`vd[31:0] = dot16(vs1, vs2)`
- `vdot16acc.vv`（`funct7=0x07`，`LMUL == m1`、`vl ≥ 16`）：`vd[31:0] = (old_vd[31:0] + dot16) mod 2^32`

在微架构上，[`VIMacU.scala`](rtl/src/main/scala/xiangshan/backend/fu/wrapper/VIMacU.scala)（与 [`vdot16_acc_csa_pipe2.v`](docs/synthesis/vdot16_acc_csa_pipe2.v) 通过 Yosys/ABC 全空间等价证明 `CHISEL_VDOT_EQUIV=PASS`）采用 **2 级流水统一 16-term 融合 Baugh-Wooley + `Cut@4` TDM Dadda 进位保留树（Stage 0: 982 FA + 19 HA, 64b `vdotS1Bus`; Stage 1: 27 FA + 3 HA）+ 共享偏置 `0xFFF81000` + 16 位 4 级 Sklansky CPA + 12 位晚进位预选进位选择 + 双向操作数隔离**（**109 FFs**），在 `CertainLatency(2)` 内完成。

- **功能与边界测试**：[基础边界测试](sw/vdot/) 与 [软件内联头文件](sw/include/xs_vdot.h) 覆盖全部 4 条指令、`vdot16` 封装与全尾块回归（[tests/tails](tests/tails/)）。
- **异常与投机冲刷测试**：[124 组异常与乱序恢复测试](tests/exceptions_and_spec/)（覆盖 `VS=Off`、`vill=1`、`vstart≠0`、`vm=0`、`SEW`/`LMUL`/寄存器组未对齐、`vl < 8/16`、$2^{32}$ 回绕、`vd==vs1/vs2` aliasing 及分支误预测投机冲刷）与 [非法 e16 用例](tests/illegal_e16/)。
- **协同仿真与端到端负载**：27 套香山 RTL × NEMU DiffTest 全部通过（[finals_run](tests/results/)）；含 [6 档边缘 LLM GEMV](tests/gemv/)、[2 层 INT8 Tiny-LLM](tests/tiny_llm/) 与真实预训练模型 [`Stories260K` 36 投影回放](tests/stories/)。

| 实测维度 | 标准 RVV 基线 | 自定义指令 | 加速比 / 收益 |
| --- | ---: | ---: | --- |
| [依赖链延迟](tests/results/STEP8A_LATENCY_SUMMARY.txt)（`vdot` / `vdot16`，周期/次） | 21.69 | 6.03 / 6.03 | **3.60×** |
| [独立运算稳态开销](tests/results/STEP7D_PERFORMANCE_SAMPLES.csv)（`vdot.vv`，周期/次） | 5.0117 | 1.0508 | **4.77×** |
| [16×64 INT8 GEMV](tests/results/STEP9_GEMV_SUMMARY.txt)（朴素 / 分块 / 强宽 RVV / `vdot16acc`，周期） | 1346.33 / 637.67 / 542.67 | 127.67 | **10.55× / 4.99× / 4.25×** |
| [Tiny-LLM 4-Token 同构建](tests/results/model/finals_pair/summary.txt)（`rvv` / `vdotacc`，周期） | 276,070 | 76,315 | **3.62×**（`15.20×` vs Scalar） |
| [`Stories260K` 36 投影 RTL](tests/results/stories/replay/run.log)（`RVV_WIDE` / `VDOT16ACC`，周期） | 176,707 | 40,429 | **4.37×**（`2.20×` vs 8-term） |
| [45nm PPA（V1 8-term：`vdot_acc_csa_pipe2`）](docs/synthesis/SYNTHESIS_ANALYSIS.md)（133 FFs） | 4,173.54 µm² / 1,829.62 ps | 4,271.96 µm² / 1,195.66 ps | **延迟 −34.6%，面积 +2.4%** |
| [45nm PPA（V2 终版：`vdot16_acc_csa_pipe2`）](docs/synthesis/SYNTHESIS_LIB_RESULT.txt)（109 FFs，`&nf` / `FA_X1`） | 4,173.54 µm² / 1,829.62 ps | 7,786.62 / 6,604.25 µm² · 1,066.25 ps | **延迟 −41.7%（937.9 MHz），能效 2.12 pJ/dot8** |

当前默认 `vdot16acc` GEMV 内核在 `e8,m1,vl=16` 下消除冗余 `vsetivli` 并把偶数/奇数累加器打包写回穿插进计算周期，[三次实测](tests/results/STEP9_GEMV_SUMMARY.txt)均值 **127.67 拍**（`128/126/129`），相对同构最强宽归约 RVV（`542.67` 拍）提速 **4.25×**。

[Tiny-LLM 同构建配对实验](tests/results/model/finals_pair/summary.txt)中，四后端（`scalar 1,160,008` / `rvv 276,070` / `vdot 219,932` / `vdotacc 76,315`）均生成 `14, 31, 6, 29` 并与 NEMU/QEMU 16,384 logits 零误差匹配；`vdotacc` 结合 64B 对齐、无除法 `isqrt`/`scale`、外提 `vcsr`、守卫标量预取与 4 头合并 `cie_mix64`，相对同构建 `rvv` 达 **3.62×**。

硬件与系统级验证已全量闭环：

- **27/27 全系统 XiangShan × NEMU DiffTest 回归**：覆盖 [124 组异常与投机冲刷](tests/results/FINALS_EXCEPTIONS_AND_SPEC.log)、[256 组×4 指令随机回归](tests/results/STEP8B_RANDOM_SUMMARY.txt)（100% 通过）与全部内核/模型测试。
- **8 变体 1,000,000 周期 Verilator 联合仿真**：[`run_verilator.sh`](docs/synthesis/run_verilator.sh)（含 `vdot16_acc_csa_pipe2`、`VERILATOR_1M_ALL_PASS`）。
- **Icarus Verilog 功能回归**：[`tb_vdot_units.v`](docs/synthesis/tb_vdot_units.v)（`PASS=1031 FAIL=0`，[日志](docs/synthesis/iverilog_tb_vdot_units.log)）+ [`tb_vdot_v2.v`](docs/synthesis/tb_vdot_v2.v)（`PASS=4014 FAIL=0`，[日志](docs/synthesis/iverilog_tb_vdot_v2.log)）。
- **V1 + V2 形式化证明与 Chisel-SV 等价闭环**：[`run_formal.sh`](docs/synthesis/run_formal.sh)（`ALL_5_THEOREMS_PROVED_100_PERCENT_BIT_EXACT`）+ [`run_formal_v2.sh`](scripts/run_formal_v2.sh)（5-Proof 含变异自检 `FORMAL_VDOT16_V2_PROVED=PASS`）+ [`run_formal_chisel_equiv.sh`](scripts/run_formal_chisel_equiv.sh)（`CHISEL_VDOT_EQUIV=PASS`）。

## 构建与运行

在仓库根目录可直接运行本地分析、测试向量生成与全套硬件 EDA 验证（无需 Linux 仿真器）：

```bash
bash scripts/run.sh report
bash scripts/run.sh cases 256 20261127 > /tmp/random_cases.h
bash scripts/run.sh verilator   # 8 变体 1,000,000 周期 Verilator 联合验证
bash scripts/run.sh formal      # V1 5 项 + V2 5 项形式化证明 + Chisel-SV 等价
bash scripts/run.sh iverilog    # Icarus Verilog 回归：7 变体 1,031 组 + 16 路 4,014 组
bash scripts/run.sh synth       # Verilator + NanGate45 10 变体综合 + Formal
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

- [总决赛设计报告（PDF，12 页）](docs/香山昆明湖%20V2%20自定义向量点积指令设计与验证.pdf)
- [详细技术报告（Markdown）](docs/DCIE2026_总决赛技术报告.md)
- [官方赛题与评审要求](reference/官方赛题与评审要求.md)
- [作品提交流程指南](reference/作品提交流程指南.md)（按指南加密后同步至 [XiangShanLab](https://github.com/OpenXiangShan/XiangShanLab)）
