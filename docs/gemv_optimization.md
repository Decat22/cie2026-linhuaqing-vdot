# 昆明湖 V2 上的 16×64 INT8 GEMV 调度实验

## 测量范围

输入是连续行主序的 1024 字节权重和 64 字节激活，输出 16 个 INT32。目标平台的 VLEN 为 128 位。所有方案直接读原矩阵，不需要预打包。第一代 8 项内核每次调用执行 16 条 `vdot.vv` 和 112 条 `vdotacc.vv`，当前 16 项全宽内核则执行 16 条 `vdot16.vv` 和 48 条 `vdot16acc.vv`。本轮沿用修正译码后的香山与 NEMU，指令语义、RTL 和时钟约束均保持不变。

[第一代四档实测](../tests/results/gemv_direct/gemv_run.log)中，朴素 RVV、分块 RVV、单独点积和融合累加分别平均用时 1349.00、638.33、489.33 和 275.33 周期。该段记录保留用于比较 8 项 `vdot`/`vdotacc` 调度。原融合内核同时更新两行，16 个输出寄存器一直保留到最后。它每次读取 16 字节权重，再用一次滑移取得高 8 字节。每行有八次连续依赖的点积，16 个输出只形成两条同时活跃的依赖链。

## 功能快验

在 Fedora 运行 `bash tests/gemv/qemu_check.sh`。六个内核各检查 512 组输入，覆盖 64 个单点激活、正负极值乘积和固定种子随机矩阵。权重和激活分别贴紧不可访问页的前后边界，输出两端设置哨兵。检查在 Linux 用户态运行，要求 VLEN=128、4 KiB 页。临时汇编副本省略机器态 CSR 写入，并用[标量替代宏](../tests/tiny_llm/qemu/dot.inc)计算自定义点积。该检查可定位地址、调度和写回错误。自定义指令的硬件语义和性能仍由下述香山 DiffTest 验证。

## Step 9 · 16 项全宽内核复测

当前默认入口是 [`tests/gemv/vdot16_gemv.S`](../tests/gemv/vdot16_gemv.S)。每行使用 1 条 `vdot16.vv` 与 3 条 `vdot16acc.vv`，16×64 GEMV 共执行 16 条首项指令和 48 条累加指令，权重不预打包，每八行输出压入两个相邻的向量寄存器后写回。`DOT64_4ROW` 将四行累加链交错，保持权重寄存器占用在 16 个 VPR 以内，并在当前四行计算尾部预取下一组四行权重。

[未预取版本](../tests/results/gemv_v16/baseline.log)在 `fedora` 的 P-Core `0-3`、`emu_t4` 与 NEMU DiffTest 上复测三次，结果为 `144 / 143 / 144` 周期，平均 `143.67`，退休指令为 `103`，`GEMV_ALL_PASS` 且六个后端的 mismatch 均为零。相对分块 RVV 平均 `637.00` 周期为 `4.43×`，相对朴素 RVV 平均 `1340.33` 周期为 `9.33×`。

### 尾部预取候选

在保持指令数量和结果寄存器布局不变的前提下，`DOT64_4ROW` 的最后四个点积之间插入下一组权重的四次 `vl4re8.v`。这样加载延迟与当前四行的最后一段累加重叠，下一次宏调用可以直接消费已经就绪的权重。[预取版本](../tests/results/gemv_v16/prefetch.log)在 P-Core `0-3` 上三次结果为 `133 / 133 / 134` 周期，平均 `133.33`，退休指令仍为 `103`，六个后端 mismatch 均为零。相对 `143.67` 周期基线下降约 `7.2%`。

同一预取镜像的朴素、分块和宽归约 RVV 分别为 1340.33、637.67 和 562.33 周期，对应加速比为 10.05×、4.78×、4.22×。[指针更新交错](../tests/results/gemv_v16/pointer.log)为 `134 / 133 / 134` 周期，平均 133.67，未进一步降低周期。用 `python3 scripts/summarize_gemv.py tests/results/gemv_v16/prefetch.log` 可以复核六档样本。

写回顺序候选曾将 0–7 行的 `PACK8_STORE` 移到下一组权重加载之前，首个样本为 `153` 周期，未达到基线，因此没有合入。

### 结果排列与写回

将前四行结果放在 v24、v26、v28、v30，后四行放在 v25、v27、v29、v31。每个点积的结果在第 0 个元素。先用四次 `vslideup.vi` 组合相邻的两行，再用两次滑移覆盖第 2、3 个元素。六次滑移共用一次 e32 配置，最后用 `vs2r.v` 一次写回八行。末组没有预取，访问范围限定在 1,024 字节权重内。

| 方案 | 周期样本 | 平均周期 | 平均 instret |
| --- | --- | ---: | ---: |
| [四行尾部预取](../tests/results/gemv_v16/prefetch.log) | 133 / 133 / 134 | 133.33 | 103.00 |
| [相邻寄存器写回](../tests/results/gemv_v16/pack.log) | 128 / 128 / 128 | 128.00 | 101.33 |
| [两行一组加载](../tests/results/gemv_v16/pairs.log) | 131 / 132 / 132 | 131.67 | 84.00 |
| [合并 16 行写回](../tests/results/gemv_v16/store.log) | 131 / 130 / 131 | 130.67 | 99.00 |

按周期选择相邻寄存器写回版本。两行一组加载的指令最少，在此固定尺寸上耗时较长。新镜像中的朴素、分块、宽归约 RVV 分别为 1340.33、637.00、562.33 周期，对应加速比为 10.47×、4.98×、4.39×。用 `python3 scripts/summarize_gemv.py tests/results/gemv_v16/pack.log` 可重建[六档汇总](../tests/results/STEP9_GEMV_SUMMARY.txt)。

## 设计依据

- [Goto 与 van de Geijn 的矩阵乘法论文](https://www.cs.utexas.edu/~flame/pubs/GotoTOMS_final.pdf)讨论了内核组织与输入数据搬运的关系。这里固定激活向量，让权重单向流过寄存器，避免为单次 GEMV 引入打包成本。
- [Frison 博士论文第 3.2 节](https://backend.orbit.dtu.dk/ws/files/124371046/phd402_Frison_G.pdf#page=58)分析了用独立结果隐藏相关延迟的条件。本实验比较两、四、八行调度，实际收益以香山周期计数为准。
- [gemmlowp 的内核设计](https://github.com/google/gemmlowp/blob/master/doc/kernel.md)将输入布局与寄存器分配一起设计。[OpenBLAS 的 RVV GEMV 讨论](https://github.com/OpenMathLib/OpenBLAS/issues/5430)说明展开度与向量寄存器占用需要一起评估。这里固定 m1，先明确 32 个向量寄存器的用途，再选择展开度。

[四行内核](../tests/gemv/tile4.S)用 v0–v7 保存激活，v8–v23 保存四行权重，v24–v31 保存两组四行结果。一次 `vl4re8.v` 读取一整行。每组先计算偏移 0、16、32、48 的低半段，原地右移八个元素，再计算偏移 8、24、40、56 的高半段。各行独立交错，首项直接写入，后续七项融合累加。64 项点积的绝对值不超过 1,048,576，调整加法顺序不会改变结果。每八行切到 e32 写回，再复用结果寄存器。

## 第一轮 · 加载粒度与写回

[对照程序](../tests/gemv/compare.c)使用固定随机种子，第一、二行权重分别为 −128、127。每个镜像只包含一组对照，预热后交替改变先后顺序。每次调用后核对全部输出和两端哨兵。计时包含向量配置、输入读取、点积与写回，排除开启 VS、参考计算、校验和串口输出。加速比取六次原版周期和除以候选周期和。

| 方案 | 权重加载 | 写回 | 原版周期 | 候选周期 | 候选 instret | 加速比 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| l0s0 | 四行逐向量 | 普通 | 405.00 | 322.00 | 360 | 1.258× |
| l0s1 | 四行逐向量 | 分段 | 405.00 | 518.83 | 356 | 0.781× |
| **l1s0** | **每次一行** | **普通** | **405.17** | **295.17** | **248** | **1.373×** |
| l1s1 | 每次一行 | 分段 | 405.00 | 491.17 | 244 | 0.825× |
| l2s0 | 每次两行 | 普通 | 405.00 | 296.50 | 229 | 1.366× |
| l2s1 | 每次两行 | 分段 | 405.00 | 496.67 | 226 | 0.815× |
| eight | 八行逐向量 | 普通 | 405.00 | 322.00 | 351 | 1.258× |

[七组原始采样摘录](../tests/results/gemv_sweep/)均有 AB_PASS 和 HIT GOOD TRAP。每个 AB 行依次记录序号、原版周期、候选周期、原版 instret、候选 instret。第一轮选择 l1s0，六次分别为 295、295、295、295、295、296 周期，平均周期下降 27.15%，instret 从 329 降至 248。计数器读数受采样边界影响，不能直接当作静态指令数。

l2s0 只慢 1.33 周期，且 instret 更低。两者差距较小，结果只代表当前镜像与输入。分段写回使用 vl=1 的 `vsseg8e32.v`，三种加载下均变慢。仅凭周期和 instret 无法把差异归因于某个具体流水级。八行版本与四行逐向量版本的指针更新、激活加载和写回时机也有差异。

[四档复核](../tests/results/gemv_sweep/gemv_run.log)使用原基准输入，融合内核三次为 296、302、302 周期，平均 300 周期。[边界测试](../tests/results/gemv_sweep/edge/run.log)覆盖每组首尾位置和三个特殊输入。

## 第二轮 · 滑移时机和数据依赖

[第二轮调度](../tests/gemv/schedule.inc)用 v0–v3 保留四个低半段，v4–v7 保存高半段，消除三条激活复制指令。最后一组权重不再更新指针，末尾省去一次输出指针更新和一次向量配置。以下均与第一轮 l1s0 同镜像对照。表中是六次平均周期。

| 滑移时机 | e32 普通写回 | 提取到整数寄存器后写回 | e8 写四字节 |
| --- | ---: | ---: | ---: |
| 四组低半段全部计算后 p0 | 297.50 | 301.17 | 297.50 |
| 每组四行低半段计算后 p1 | **276.00** | 282.00 | **276.00** |
| 每两组低半段计算后 p2 | 280.00 | 未测 | 未测 |

[七组配对结果](../tests/results/gemv_timing/)中，p0s0 的 instret 从 248 降为 241，平均周期却略有增加。p1s0 和 p2s0 的 instret 同为 240，平均周期相差 4。将每组低半段消费后的滑移提前，可以给高半段操作留下更多准备时间。这是对调度差异的解释，尚无分执行端口的停顿计数。p1s0 和 p1s2 的六次周期相同，默认选择与 INT32 输出类型一致的 e32 写回。p1s0 对照为 295.50 周期，降幅 6.60%。

## 最终复核

[三种种子的直接对照](../tests/results/gemv_direct/)使用 20261222、20261127、20261219，三份二进制的 SHA-256 互不相同。每次都在同一个镜像中先后执行原双行内核和最终四行内核，顺序交替。18 对样本全部从 405 降到 276 周期，周期下降 31.85%，instret 从 329 降到 240，下降 27.05%。计数相同说明这组固定长度、无数据分支的代码对三组数据表现一致。样本共享模拟环境，不能据此估计不同硬件或模型上的波动。

[原四档程序的实测](../tests/results/gemv_direct/gemv_run.log)仍保留原权重生成方式、预热、执行顺序和计时边界。每档三次，四个 mismatch 均为零，DiffTest 以 GOOD TRAP 结束。

| 内核 | 周期样本 | 平均周期 | 相对最终版的周期倍数 |
| --- | --- | ---: | ---: |
| 朴素 RVV | 1402 / 1331 / 1314 | 1349.00 | 4.90× |
| 分块 RVV | 674 / 627 / 614 | 638.33 | 2.32× |
| vdot | 522 / 473 / 473 | 489.33 | 1.78× |
| vdotacc | 276 / 275 / 275 | 275.33 | 1.00× |

与原四档记录的 405.67 周期相比，融合内核减少 32.13%。更严格的同镜像收益以上述直接对照为准。整套程序包含初始化、其他三档、校验和串口输出，总周期从 129106 变为 128610，不能把单个内核的加速比套用在整套程序上。

[边界复核](../tests/results/gemv_direct/edge_run.log)通过 19 组用例。[通用头文件回归](../tests/results/gemv_direct/tails_run.log)覆盖长度 0–65 的三种点积实现，以及 0–7 行、11 种列宽的 88 组矩阵。原里程碑截断的 [benchmark 补跑](../tests/results/gemv_sweep/benchmark_run.log)已取得五份完整样本和 GOOD TRAP，256 次纯计算为 270 对 1283 周期，含输入输出为 1777 对 2545 周期。这项测量使用原微基准，独立于 GEMV 优化。

## Tiny-LLM 投影

[投影入口](../tests/tiny_llm/projection.h)在行数为正且为 8 的倍数时选择专用路径。64 列只需预载一次激活。128 列在每八行内先算低 64 列，再以融合累加处理高 64 列，保留 v24–v31 中的部分和。四个权重指针均按 0、512、64、576、1024 的相对偏移前进。其他形状仍使用通用内核。

[前一版测量](../tests/results/gemv_direct/projection_run.log)中，64×128 回退路径比原实现慢 2.1%。[最终投影复核](../tests/results/projection_128/projection_run.log)为每个尺寸分别预热，随后按原版、新版顺序各计时一次，逐行与标量结果比较。日志中的 PROJ 字段依次为行数、列数、原版周期和新版周期。

| 矩阵尺寸 | 原版周期 | 新版周期 | 周期下降 |
| --- | ---: | ---: | ---: |
| 32×64 | 805 | 610 | 24.22% |
| 64×64 | 1569 | 1102 | 29.76% |
| 128×64 | 3016 | 2231 | 26.03% |
| 64×128 | 2790 | 2216 | 20.57% |

这些数据只覆盖投影函数。两层模型已交叉编译，本轮没有测量完整自回归推理时间。每个投影尺寸只有一次热身后采样，表中降幅适用于本次镜像。

后续的[四头注意力与 GEMV 调度复测](attention_optimization.md)记录了新增的 14 个候选及缓存长度 1–8 的打分结果。

## 复现

在已配置 AM_HOME、NOOP_HOME、NEMU_HOME 的 Linux 环境下，每轮使用新的输出目录。每个扫描脚本依次构建，再并行运行配对实验和针对当前默认内核的边界测试。双行基线、第一轮四行与最终四行内核分别位于 [gemv.S](../tests/gemv/gemv.S)、[tile4.S](../tests/gemv/tile4.S)、[schedule.S](../tests/gemv/schedule.S)。

```bash
bash tests/gemv/sweep.sh /tmp/gemv-loads loads
bash tests/gemv/sweep.sh /tmp/gemv-timing timing
bash tests/gemv/sweep.sh /tmp/gemv-direct direct
python3 tests/gemv/summarize_sweep.py tests/results/gemv_sweep loads
python3 tests/gemv/summarize_sweep.py tests/results/gemv_timing timing
python3 tests/gemv/summarize_sweep.py tests/results/gemv_direct direct
bash scripts/run.sh gemv
RUN_KERNEL_TESTS=1 bash scripts/run_all_linux.sh
```

最终复核使用 CPU High-RAM、GCC 13.3、[nexus-am 1f5522a](https://github.com/OpenXiangShan/nexus-am/tree/1f5522a67fa5be1d93180bccbc4330681144db30) 和热启动二进制。两次会话中的 emu、NEMU 校验值相同。下表给出 SHA-256。

```text
8f1ce83cd74462175ad2e85aa1cccf2b7f696687d349987abec9a2b0b7f9308f  emu
fe14626f4014c83b5f9d5ece91cbb0d9e8ec262490b0b57682234e605ef96e8d  riscv64-nemu-interpreter-so
166289aaae6d1bd86a451f5ade5654b902669b2c95721da78fb37ea6293b7079  cie2026-vdot-gemv-riscv64-xs.bin
d85ede8673e4489f4b2916e8e13c735ab48818d1807b57c62f202b1beb4dcb53  cie2026-projection-riscv64-xs.bin
```
