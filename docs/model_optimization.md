# Tiny-LLM 整数推理与测量方法

模型采用两层解码器、四个注意力头、64 维隐藏状态、128 维前馈层和 32 项词表。权重共 86,848 字节。每次从 token 5 开始，连续生成四步，每一步都用上一步的输出索引词嵌入。固定种子为 0x20261219。

## 正确性和比较范围

[独立参考](../tests/tiny_llm/oracle.py)用 Python 整数除法、整数平方根和逐项点积生成权重及每一步的全部 logits。[主机测试](../tests/tiny_llm/test_oracle.py)将原始 C 初始化结果逐字节与参考比较。默认提示的输出为 14、31、6、29。独立镜像只改变选择后端的一个字节。每次都从新仿真进程起跑，计时覆盖四次前向传播、缓存写入和贪心选择，权重生成、结果核验和串口输出在计时之外。

串行回归保留原 C 初始化，去掉了融合后端独有的预热。每次生成在读取 0 到当前位置之前都会写入当前层的位置，因此重复使用缓存不需要清零。全提示回归依次测试 32 个起始 token、四个后端、四个生成位置和 32 个输出分量，共比较 16,384 个 logits。Python 参考逐步计算完整 Q、K、V 和加权平均，独立于下述快捷路径。

## 算法和内核

- [RMSNorm 论文](https://arxiv.org/abs/1910.07467)以一行的均方根为公共尺度。本模型保留原来的整数定义，先对平方和除以 64，向下取整、加 1，再取整数平方根。平方和最大为 2^36，累加器为 64 位。用不小于平方根的二次幂作为牛顿迭代初值，首轮除法转成移位。
- [Granlund 和 Montgomery 的不变除数研究](https://blol.org/wp-content/uploads/2008/01/divcnst-pldi94.pdf)提供了用乘法替代重复除法的思路。这里根据模型范围选取乘数。设分子绝对值至多 2^22，除数 d 为 1 到 32768。取 m = floor(2^s / d) + 1，标量使用 s = 38。[向量实现](../tests/tiny_llm/scale.S)在 d 为 1 或 2 时取 s = 30，使用加宽乘法。3 ≤ d ≤ 1023 时取 s = 32，1024 ≤ d ≤ 32768 时取 s = 38。这两段均用 `vmulh` 取有符号乘积的高 32 位，再算术右移 0 或 6 位。三个区间都满足 2^s > 2^22 × d，且 m 能放入有符号 32 位。非零分子的商绝对值增量严格大于零，且至多为 2^22 / 2^s，小于 1/d。因而不会跨越下一整数。负数算术右移后加一，恰好恢复向零截断，负数整除也成立。[主机检查](../tests/tiny_llm/test_fixed_point.c)逐一验证全部 32,768 个除数的乘数、移位范围和误差上界，并用整除边界及随机输入核对 11,728,306 个带符号商。
- [llama2.c 的加权求和](https://github.com/karpathy/llama2.c/blob/master/run.c#L284-L298)按历史位置遍历，内层遍历一个头的通道。[混合内核](../tests/tiny_llm/mix.S)一次读取 16 个通道，按 64 字节步长访问下一位置，通过 vwmacc.vx 累加。最大打分产生权重 1024，因此分母范围为 1024 到 8192。所有权重为正，均值落在 INT8 范围。第一个位置只有一个值，直接用它作为上下文，仍写入 K 和 V。四步点积从 42,144 降到 41,104 个 dot8 等价操作，四个后端共享这一变化。
- [RVV 指令规范](https://github.com/riscvarchive/riscv-v-spec/blob/master/v-spec.adoc)规定了加宽乘法和加宽归约的元素宽度。标准 RVV 候选每组计算 64 个字节乘积，以 32 位归约，避免两个 16384 相加导致有符号 16 位溢出。单独 vdot 候选用平衡加法树合并八个部分和。融合路径沿用[四行投影](gemv_optimization.md)和[四头打分](attention_optimization.md)。

## 当前全模型记录与快速交叉检查

以下数据来自 Fedora 上的香山 RTL 与 NEMU DiffTest。每个镜像使用相同的固定权重、起始 token 和四步校验，输出均为 `14 31 6 29`。表内周期和退休指令取自 `MODEL_PASS 3`，不含串口输出和核验。

| 融合后端 | 周期 | 退休指令 |
| --- | ---: | ---: |
| [提前载入下一组权重](../tests/results/model/v16/pre/vdotacc.log) | 82,160 | 44,771 |
| [再使用 32 路归一化](../tests/results/model/v16/pre32/vdotacc.log) | 80,269 | 44,011 |
| [再合并投影量化和门控打包](../tests/results/model/v16/qf/vdotacc.log) | 79,430 | 42,981 |

在 K=64 时，输入只占 v0–v3。用空闲的 v4、v5 与 v28–v31 临时保存点积结果，可以直接在 v24–v27 收齐 16 行。投影用一次 16 路窄化和裁剪写回，余下 8 行走原路径。前馈层分别把 8 个门控值和 8 个上投影值放入相邻寄存器组，省去两寄存器复制，保留末尾 4 行处理。相对同一归一化版本，周期下降 1.05%，退休指令减少 1,030 条。[边界测试](../tests/results/model/v16/qf/vdot16_run.log)覆盖 11 组投影、12 组门控和 9 组前缀。

在完整 RTL 仿真前，可以用 Linux 用户态 QEMU 做汇编布局和标量参考的快速交叉检查。脚本只在临时副本中替换自定义点积编码，不把替换结果用于生产镜像，也不能代替 XiangShan + NEMU DiffTest 的周期结论。

```bash
bash tests/tiny_llm/qemu/check.sh
```

该检查覆盖 `vdot16_kernels`、后处理、缩放、混合、平方和、32 个起始 token、四个后端和 16,384 个 logits。[保护页检查](../tests/tiny_llm/qemu/guard.c)在 Linux 用户态把每个数组分别贴紧前后两侧的不可访问页。K=64、128 的投影和残差覆盖 8 到 128 行的全部 8 的倍数，门控覆盖 4 到 128 行的全部 4 的倍数，包含一次经过 16、8、4 三段的 28 行用例。注意力打分覆盖长度 0 到 8。各项均与标量结果逐元素比较。

## 香山后处理实测

每行只比较同一内核的配对周期和。前四项来自[后处理日志](../tests/results/model/post_run.log)，最后一项来自[缩放日志](../tests/results/model/scale_run.log)。每项都通过 DiffTest，最终到达 GOOD TRAP。计时包含函数调用和向量配置。后处理测试将部分输出偏移一个元素以检查前后哨兵，和整模型的对齐布局存在差异。

| 操作 | 样本数 | 标量周期和 | RVV 周期和 | 加速比 |
| --- | ---: | ---: | ---: | ---: |
| 64 项量化 | 4 | 1602 | 426 | 3.76× |
| 128 项门控 | 4 | 2991 | 1341 | 2.23× |
| 64 项残差 | 4 | 1441 | 436 | 3.31× |
| 64 项平方和 | 4 | 644 | 384 | 1.68× |
| 64 项 RMS 缩放 | 10 | 6008 | 2563 | 2.34× |

## 注意力加权汇总

[四头配对计时](../tests/results/model/mix_run.log)每个长度按头交替执行顺序，结果与直接整数除法逐通道比较。原版按通道遍历，使用相同的标量倒数算法。长度 1 到 4 的总计为 3116 和 1179 周期。首位置直接返回 V 的实现只需处理长度 2 到 4，这三个长度的合计为 2732 和 960 周期。单独内核的周期不含投影、打分和指数近似。

| 位置数 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 标量 | 384 | 730 | 976 | 1026 | 1102 | 1241 | 1284 | 1383 |
| RVV | 219 | 287 | 316 | 357 | 398 | 425 | 437 | 464 |

## 复现

在仓库根目录运行。Linux 仿真环境需要 AM_HOME、NEMU_HOME 和 NOOP_HOME，后者指向含 build/emu 的香山目录。每次指定新输出目录。

```bash
python3 -B -m unittest discover -s tests/tiny_llm
for unit in fixed_point isqrt; do
    cc -O2 -Wall -Werror -fsanitize=undefined tests/tiny_llm/test_$unit.c -o /tmp/test_$unit
    /tmp/test_$unit
done
STANDALONE_ONLY=1 CHECK_PROMPTS=1 bash tests/tiny_llm/parallel.sh /tmp/model-functional
bash tests/tiny_llm/parallel.sh /tmp/model-rtl
python3 tests/tiny_llm/check_model.py /tmp/model-rtl
```

[OpenXiangShan/NEMU](https://github.com/OpenXiangShan/NEMU/tree/53bcb5686f8fd05248ae98546b7dc04bdca1bbb0) 在该版本应用 [NEMU 补丁](../sim/NEMU_PHASE3_VDOT_FINAL.patch)。独立执行使用 riscv64-xs_defconfig，共享库使用 riscv64-xs-ref_defconfig。两者可在独立工作树构建。独立执行的计数器不代表硬件周期，报告工具要求 RTL 日志包含 DiffTest 启动标记、唯一的模型记录、正确 token、成功退出和 GOOD TRAP。

## 四步自回归生成

[基线镜像](../tests/results/model/baseline/)采用 440331c 的测量入口，[优化镜像](../tests/results/model/candidate/)对应 befef21，构建脚本调整后复编逐字节一致。每个数据点来自一次独立进程。周期和退休指令取自 MODEL_PASS 标记，包含两层解码器在四个位置的完整推理。各后端都通过四个 token 和 128 个 logits 的检查。每个进程末尾的 ROB 计数还包括启动、校验和串口，因此只用于观察执行特征。

| 后端 | 基线周期 | 优化周期 | 周期降幅 | 基线 instret | 优化 instret |
| --- | ---: | ---: | ---: | ---: | ---: |
| 标准 RVV | 372489 | 263197 | 29.34% | 392930 | 59161 |
| 单独 vdot | 296209 | 211840 | 28.48% | 358122 | 144547 |
| 融合累加 | 195795 | 140208 | 28.39% | 184658 | 100249 |

优化版中，融合累加每个 token 平均 35052 周期。它相对同版 RVV 为 1.877×，相对同版 vdot 为 1.511×。RVV 退休指令最少，但每次宽归约处理 64 项，指令条数无法直接衡量运行时间。整程序记录中，融合累加的分支提交从 22251 降到 3793，加载提交从 19230 降到 7903。部分延迟计数出现接近 2^64 的异常值，未用于解释周期变化。

### 融合后端分阶段结果

| 改动累计到 | 周期 | 较上一阶段减少 | instret |
| --- | ---: | ---: | ---: |
| [基线](../tests/results/model/baseline/vdotacc.log) | 195795 | — | 184658 |
| [重复除法转换、平方和扩宽](../tests/results/model/variants/fixed.log) | 191125 | 4670 | 196107 |
| [向量后处理](../tests/results/model/variants/vpost.log) | 153411 | 37714 | 141276 |
| [RMS 缩放与 V 加权汇总](../tests/results/model/variants/mixed.log) | 141960 | 11451 | 103273 |
| [平方根初值、首位置简化及新版镜像](../tests/results/model/candidate/vdotacc.log) | 140208 | 1752 | 100249 |

每次重新链接都可能改变代码布局。相邻行的差值属于该组改动，不能据此单独归因于其中一条指令。

### 投影配对复测

早期[标准 RVV](../tests/results/model/wide4_run.log)和[单独 vdot](../tests/results/model/tree4_run.log)在每轮结束后立即输出，均在第三轮观察到候选回退。复测把串口输出移至八轮之后，先预热、交替执行先后顺序并核对输出和哨兵。以下是每个 16 行形状的八次周期和，32 对样本中的候选都更快。

| 内核 | 列数 | 旧版 | 新版 | 加速比 |
| --- | ---: | ---: | ---: | ---: |
| [标准 RVV](../tests/results/model/wide_run.log) | 64 | 6545 | 4841 | 1.35× |
| 标准 RVV | 128 | 11801 | 8821 | 1.34× |
| [单独 vdot](../tests/results/model/tree_run.log) | 64 | 5186 | 3890 | 1.33× |
| 单独 vdot | 128 | 9475 | 7501 | 1.26× |

[融合内核的滑移实验](../tests/results/gemv_grouped/)把多个物理寄存器视为连续的向量组，滑移后每个寄存器只读取低八字节。LMUL 2、4、8 的平均周期为 332.67、409、654，同镜像对照为 276、276、276.67。三组都减少了指令数，18 次计时没有一次快于默认内核。保留 m1 调度。可用 `bash tests/gemv/sweep.sh /tmp/grouped grouped` 复测。

### 128 列下投影面板复用

`cie_reuse128` 把连续的 16 行分成两个八行块，交替计算上下半段，使第二块复用仍驻留在向量寄存器中的激活高半部分。它只接管 `rows % 16 == 0 && cols == 128` 的融合投影；其余形状仍走原调度。六次交替顺序的配对测试中，旧调度周期和为 13,141，新调度为 12,869（减少 2.07%）。完整模型的一次独立运行从融合基准的 140,208 降到 136,772 周期（减少 2.45%），四个 token、DiffTest 和 GOOD TRAP 均通过。结果见[配对投影测试](../tests/results/model/reuse_run.log)和[完整模型记录](../tests/results/model/panel/vdotacc.log)。其他后端的面板构建记录也已保存，但该调度仅由融合后端调用，不用它们作性能归因。

### 标量四行展开候选

可选的 `SCALAR_TILE4` 让四行共享一次激活加载，并把列循环按四项展开。候选完整模型输出正确的四个 token，DiffTest 和 GOOD TRAP 通过，记录在[候选结果](../tests/results/model/variants/unroll4.log)，单次测得 379,797 周期、1,329,715 条退休指令。早期复测因两份镜像相同而作废；`parallel.sh` 现在记录构建选择，`check_scalar_pair.py` 会在比较计数前拒绝选择配置错误或镜像相同的配对。

新的全量配对记录在[结果文件](../tests/results/model/variants/scalar_tile4_pair.txt)。两份镜像哈希不同，四个后端均通过模型检查、DiffTest 和 GOOD TRAP。标量后端从 660,536 降至 380,337 周期（−42.42%），退休指令从 2,437,899 降至 1,329,711（−45.46%）。这支持四行展开在标量路径上的收益。其他后端的周期也随代码布局变化：例如融合后端从 136,772 变成 139,589；因此不能把它们的差值归因于标量内核。该候选保留为可选配置，尚未把它设为默认。

实现遵循常见 GEMV 微内核的寄存器复用原则：一次读取激活元素，更新多个独立累加器。`[rvv-gemm](https://github.com/AlexanderGSC/rvv-gemm)` 的分块和展开经验及量化推理研究中的寄存器驻留输出块为这一方向提供参考，但 CPU/ISA、矩阵形状和数值路径不同，不能直接移植其性能结论。下一轮应分别测量其他行块大小，并采用哈希不同、构建选择明确、交错运行顺序的配对；每一配置都先做完整正确性检查，再比较周期。

现在 `SCALAR_TILE=2|4|8` 可选择行块，0 保持标量基线。`test_scalar_tile.py` 对三种候选分别以 UBSan 编译，并对 64/128 列、多个行数和确定性随机输入与标量参考逐项比较。全量配对复现时，分别在干净输出目录运行 `SCALAR_TILE=0 bash tests/tiny_llm/parallel.sh <baseline>` 和 `SCALAR_TILE=2|4|8 bash tests/tiny_llm/parallel.sh <candidate>`；对每个候选运行 `python3 tests/tiny_llm/check_scalar_pair.py --tile 2|4|8 <baseline> <candidate>`。正式周期结论仍需完整 RTL 日志，并应交错运行基线和候选以降低机器状态偏差。

标量 tile 扫描只影响 scalar GEMV。为了避免每个 tile 重复仿真 RVV、vdot 和 vdotacc，使用 `bash tests/tiny_llm/sweep_scalar_tiles.sh <fresh-output-dir> 2 4 8` 构建并运行 scalar backend；候选在独立进程中并行仿真。脚本保留 NEMU DiffTest 和模型输出检查，并为每个候选验证 tile 配置、镜像哈希和完整模型结果。输出目录中的 `tile0` 可复用已完成的标量基线；候选目录必须是新的。该流程减少无关 backend 的 RTL 运行量，并利用空闲 CPU 核提高整组扫描的墙钟吞吐，不改变单个 emu 进程的仿真速度。

### Colab 仿真耗时对照

本轮 CPU High-RAM 实例有 4 个物理核、8 个逻辑 CPU。热启动包中的 emu（SHA-256 为 `8f1ce83cd74462175ad2e85aa1cccf2b7f696687d349987abec9a2b0b7f9308f`）经 `objdump -Cd` 检查，`VSimTop::threads() const` 固定返回 1。tile0 完整 DiffTest 日志记录 Host time spent 为 5,357,119 ms，模型计时区为 660,536 周期。

对同一 tile0 镜像使用 `--ram-size=256MB --no-snapshot -C 3000`，每轮并发启动两个进程，以主机单调时钟计量进程启动到退出（含日志收集）。

| 运行参数 | 第一轮 | 第二轮 |
| --- | ---: | ---: |
| `--diff=/content/NEMU/build/riscv64-nemu-interpreter-so` | 25.973 s | 23.418 s |
| `--no-diff` | 26.009 s | 23.716 s |

短测只覆盖启动阶段，无法推断模型主体内的 DiffTest 开销。两轮都未显示关闭校验的收益。扫描时强制开启 DiffTest，缺少基线时将 tile0 和候选一起启动。完成后按通过校验的周期数排名，包含 tile0，平局取较小 tile。每个配置只仿真一次。独立调用 parallel.sh 时可设置 `NO_DIFF=1` 用于耗时对照。

### 重复构建与计时

在同一台机器、同一运行环境下重复迭代时，可以给 `parallel.sh` 或 `sweep_scalar_tiles.sh` 设置 `RTL_CACHE_DIR`。例如在仓库根目录执行以下命令，每次使用新的结果目录。

```bash
RTL_CACHE_DIR=/content/rtl-cache bash tests/tiny_llm/sweep_scalar_tiles.sh /content/tiles-a
RTL_CACHE_DIR=/content/rtl-cache bash tests/tiny_llm/sweep_scalar_tiles.sh /content/tiles-b
```

每次都会重新构建镜像。缓存按后端、镜像内容、emu 和参考库的路径及内容、同目录的 constantin.txt 和固定仿真参数区分。同一键的并发请求共用文件锁。只有退出码为零，且通过 DiffTest 启动、token、计数和 GOOD TRAP 检查的日志才会写入缓存。读取时复核校验和与模型输出。命中后输出目录会有对应的 `<backend>.reused`，日志中的路径和主机时间属于原始运行。独立 NEMU 预检不使用缓存，`NO_DIFF=1` 也会绕过缓存。

默认关闭缓存。更换系统库、运行环境或外部配置后应换用新缓存目录。测主机速度时不设置 `RTL_CACHE_DIR`，并使用全新输出目录。比较两个 emu 构建可运行以下命令。

```bash
python3 tests/tiny_llm/bench_emu.py "$EMU_A" "$EMU_B" "$IMAGE" "$REF" /content/emu-ab --cycles 22000
```

脚本按 A、B、B、A 顺序计时，要求相同后端和退休指令数。运行必须到达 MODEL_BEGIN 且还未完成生成。短测用于比较相同执行前缀的主机耗时，完整回归仍以 MODEL_PASS 和 GOOD TRAP 为准。

### 透明大页对照

在同一 CPU High-RAM 实例上，三个 scalar 候选并发运行，另一个 emu 顺序测 tile0。使用 glibc 2.39，内核 THP 模式为 madvise。四轮都启用了 DiffTest，进入 MODEL_BEGIN 0，在 22,000 周期退休 37,535 条指令，退出码均为 0。启动后约 3 秒从 smaps_rollup 采样。

| 顺序 | glibc.malloc.hugetlb | AnonHugePages | 进程耗时 |
| --- | ---: | ---: | ---: |
| A1 | 0 | 0 MiB | 189.417 s |
| B1 | 1 | 22 MiB | 181.038 s |
| B2 | 1 | 20 MiB | 174.658 s |
| A2 | 0 | 0 MiB | 171.765 s |

A 均值 180.591 s，B 均值 177.848 s，B 耗时低 1.52%。四次耗时随时间下降，两组配对的快慢顺序相反，没有稳定收益，保留系统默认设置。复测命令如下。

```bash
python3 tests/tiny_llm/bench_emu.py "$EMU" "$EMU" "$IMAGE" "$REF" /content/emu-thp --compare-thp
```

### 比较 Verilator 线程数

[香山 16ae9ddcd 的 Makefile](https://github.com/OpenXiangShan/XiangShan/blob/16ae9ddcda54fc9a2fddffad73174cf793ac7814/Makefile) 先生成 SimTop，再调用 [DiffTest 62e4540 的 verilator.mk](https://github.com/OpenXiangShan/difftest/blob/62e4540c03c03aa947bdb67f4b6bf66f1a29c5d0/verilator.mk)。默认 `EMU_THREADS=0` 省略模型线程参数，非零值会传给 Verilator 的 `--threads`。修改编译并行度 `-j` 只影响构建。

使用已应用本仓库 RTL 补丁的完整源码树，在 Linux 上执行以下命令。脚本按默认单核 SimTop 配置构建，线程数指主机执行模型所用的线程数。两组共用生成的 SystemVerilog，分别生成 C++ 和可执行文件，原来的 `build/emu` 仍可单独使用。

```bash
BUILD_JOBS=4 bash scripts/build_emu_threads.sh 1 2
python3 tests/tiny_llm/bench_emu.py \
    "$NOOP_HOME/build/threads-1/emu" "$NOOP_HOME/build/threads-2/emu" \
    "$IMAGE" "$NEMU_HOME/build/riscv64-nemu-interpreter-so" /content/threads-ab
```

使用相同的编译器和 Verilator 版本，待其他 CPU 密集任务结束后再比较耗时。短测检验执行进度，替换常用二进制前还需比较完整模型的 token、计数、DiffTest 和 GOOD TRAP。

对照输出中的 `seconds` 为进程启动到退出的墙钟时间，`cpu_seconds` 为子进程消耗的用户态与内核态 CPU 时间总和，`avg_cores` 为后者除以前者。该比值包含仿真器的所有线程，不能单独证明模型加速。比较单个镜像的等待时间时看 `seconds`，比较固定核心预算下的多任务吞吐时还需关注 `cpu_seconds`。仅在四轮都到达指定周期上限、开始同一后端并退休相同数量的指令后，脚本才会输出平均耗时之比。

### 推理开始后的 DiffTest 对照

在同一热启动 emu 上依次运行 tile0 镜像，四轮均进入 MODEL_BEGIN 0，在 22,000 周期、37,535 条退休指令时到达 `0x80001a36`。每轮均以周期上限退出。首次采集脚本把计数后的逗号计入数字，修正后沿用第一份日志并补跑 B、B、A。四份日志均由 `bench_emu.progress` 复核。

| 顺序 | DiffTest | 主机进程耗时 | emu 内部耗时 |
| --- | --- | ---: | ---: |
| A1 | 开 | 173.079 s | 173.040 s |
| B1 | 关 | 187.543 s | 187.493 s |
| B2 | 关 | 239.054 s | 238.999 s |
| A2 | 开 | 213.651 s | 213.591 s |

三项 scalar 仿真持续并行，期间启动了 Scala 编译。A 组平均耗时 193.365 s，B 组为 213.299 s。负载变化使本次数据无法分离 DiffTest 的开销，继续默认使用完整校验。在空闲主机上可用以下命令复测。短测脚本要求四轮停止位置相同，逐轮核对 DiffTest 启动标记与请求的模式。

```bash
python3 tests/tiny_llm/bench_emu.py "$EMU" "$EMU" "$IMAGE" "$REF" /content/diff-ab --compare-diff
```

### 复用已生成的 SimTop

在已应用仓库补丁的香山目录成功执行 `make sim-verilog` 后，回到本仓库根目录打包。保存归档及命令打印的 SHA-256 值。下次使用相同版本的香山及 DiffTest，在新的解包目录中恢复。

```bash
bash scripts/pack_simtop.sh /tmp/simtop.tar.zst
mkdir /tmp/simtop-restored
tar --zstd -xf /tmp/simtop.tar.zst -C /tmp/simtop-restored
PREBUILT_SIMTOP=/tmp/simtop-restored bash scripts/build_emu_threads.sh 1 2
```

恢复路径校验香山与 DiffTest 的提交、仓库 RTL 补丁及归档文件哈希，跳过 Scala、Chisel 和 firtool，直接调用 DiffTest 的 Verilator 构建。产物写入解包目录的 `threads-1/emu` 和 `threads-2/emu`。归档只用于复现生成时的设计。修改硬件、生成参数或子模块后需重新生成并打包。依赖前端源码以外的 Verilator、C++ 工具链及参考库仍由运行环境提供。

### 完整模型的仿真器对照

短测通过后，用同一份融合后端镜像执行以下命令。将输出路径设为尚未创建的目录。

```bash
python3 tests/tiny_llm/bench_emu.py "$EMU_ONE" "$EMU_TWO" "$VDOTACC_IMAGE" "$REF" /content/full-ab --full vdotacc
```

四轮按 A、B、B、A 顺序运行，均开启 DiffTest，不传周期上限。脚本核对后端、参考 token、镜像内逐项检查后的 MODEL_PASS 和 GOOD TRAP。四次退出 PC、整程序周期与退休指令数、模型区间周期与退休指令数必须分别相同。每秒模拟周期以整程序周期计算，`full speedup` 比较两组平均墙钟耗时。主机耗时和模型区间周期分别反映仿真速度与被测处理器性能。
