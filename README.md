# DCIE2026 · 香山昆明湖 V2 向量点积指令

[2026 CIE 全国 RISC-V 高水平创新及应用大赛 · 香山社区赛道](https://rv.cie.org.cn/direction?id=8)

面向边缘端大语言模型推理，在香山昆明湖 V2 的向量乘加单元中扩展 `vdot.vv`。一条指令完成 8 对有符号 INT8 元素的乘法与求和。项目以标准 RVV 指令序列为基线，通过 NEMU 与 RTL 差分测试验证结果，并测量连续依赖计算的延迟。

## 赛题要求与评分

| 阶段 | 交付要求 | 工程入口 | 完整性分值 |
| --- | --- | --- | ---: |
| 一 · 环境部署 | 输出团队标识与 IP，保留操作日志，结合波形说明向量加法的执行过程 | [Hello](sw/hello/) · [向量加法](sw/vadd/) · [波形分析](docs/vadd_execution_walkthrough.md) | 15 |
| 二 · 指令实现 | 说明指令语义、微架构与数据通路，提交 RTL，验证正数、负数及边界输入 | [Chisel 源码](rtl/src/main/scala/xiangshan/backend/) · [功能测试](sw/vdot/) | 20 |
| 三 · 验证与优化 | 扩展 NEMU，验证与 RTL 的一致性，实现等价 RVV 基线并分析延迟加速比 | [NEMU 补丁](sim/NEMU_PHASE3_VDOT_FINAL.patch) · [基线](tests/baseline/) · [延迟分析](docs/latency_analysis.md) | 25 |

其余 40 分包括可行性 20 分、探索性 10 分、创新性 10 分。评审关注向量单元复用、用例覆盖、协同仿真原理、延迟分析，以及数据通路优化与[扩展能力](docs/vdot_design_tradeoffs_and_extensibility.md)。

## 指令与验证

在 `VLEN=128`、`SEW=8` 时，两个源寄存器各取低 8 个字节，按有符号数逐项相乘。三级加法树将 8 项乘积归约成一个有符号结果，写入 `vd[31:0]`，高 96 位清零。[汇编用例](sw/vdot/vdot.S) 中的 `vdot.vv v10, v8, v9` 编码为 `0x0294050B`。

- **功能测试**覆盖正数、负数、极值、混合符号和高半区干扰。两组输入仅改变高 8 字节时，点积应保持为 127。
- **协同仿真**由 NEMU 独立计算参考结果，通过 DiffTest 对照 RTL 的提交状态。[非法指令用例](tests/illegal_e16/) 检查 SEW 为 16 时的异常行为。
- **性能对比**采用 `vwmul.vv` 和 `vwredsum.vs` 实现等价点积。依赖链实验分别测量加法链、点积加法链和基线加法链，再扣除公共加法开销。

| 实测维度 | 标准 RVV 基线 | 自定义指令 | 加速比 / 收益 |
| --- | ---: | ---: | --- |
| [依赖链延迟](tests/results/STEP8A_LATENCY_RUN.log)（周期/次） | 21.69 | 6.03 | **3.60×** |
| [独立运算稳态开销](tests/results/STEP7D_PERFORMANCE_SAMPLES.csv)（周期/次） | 5.0117 | 1.0508 | **4.77×** |
| [16×64 INT8 GEMV](tests/results/gemv_direct/gemv_run.log)（朴素 / 分块 RVV 与融合累加，周期） | 1349.00 / 638.33 | 275.33 | **4.90× / 2.32×** |
| [45nm 数据通路 PPA](docs/synthesis/SYNTHESIS_ANALYSIS.md)（NanGate45 硅面积 / NLDM 延迟） | 4,165.56 µm² / 1,883.15 ps | 3,951.16 µm² / 882.93 ps | **延迟 −53.1%，面积 −5.1%** |

[调度实验与复现方法](docs/gemv_optimization.md)记录了两轮各七组方案。三个输入种子下，原双行和最终四行融合内核的 18 次配对测量均从 405 降至 276 周期。四档基准和配对测量的输入及调用顺序不同。

基线延迟含向量配置、清零和归约反馈。依赖链还经过写回、旁路和发射环节，因此与[功能单元内部的 2 周期延迟](tests/results/vdot_official8_wave_evidence.txt)口径不同。随机验证包含 [256 组全系统 XiangShan×NEMU 差分回归](tests/results/STEP8B_RANDOM_SUMMARY.txt)（100% 通过）与 [1,000,000 周期 Verilator 五变体流式/门控验证](docs/synthesis/run_verilator.sh)。

## 构建与运行

在仓库根目录使用 Python 3 复算已有日志或生成测试向量。

```bash
bash scripts/run.sh report
bash scripts/run.sh cases 256 20261127 > /tmp/random_cases.h
```

完整仿真依赖 Linux、[xs-env](https://github.com/OpenXiangShan/xs-env)、nexus-am、RISC-V GNU 工具链和支持 RVV 的 NEMU。仓库提供香山改动文件及补丁。以下命令适用于已配置的干净基线，香山版本为 `16ae9ddcd`，NEMU 版本为 `53bcb5686`。已集成补丁的环境可直接运行测试。

```bash
source ~/xs-env/env.sh
export XIANG_SHAN_HOME="${NOOP_HOME:-$HOME/xs-env/XiangShan}"
git -C "$XIANG_SHAN_HOME" apply "$PWD/rtl/baseline_to_official8.patch"
git -C "$NEMU_HOME" apply "$PWD/sim/NEMU_PHASE3_VDOT_FINAL.patch"
make -C "$NEMU_HOME" -j"$(nproc)"
make -C "$XIANG_SHAN_HOME" emu -j"$(nproc)"
```

```bash
bash scripts/run.sh vdot       # 编译默认边界用例
bash scripts/run.sh baseline   # 编译标准 RVV 基线
bash scripts/run.sh latency    # 编译、仿真并计算延迟
bash scripts/run.sh random 256 20261127  # 随机差分测试
bash scripts/run.sh gemv       # 边缘 LLM INT8 GEMV 四档对比测试
```

编译目标还包括 `hello`、`vadd`、`counter`、`benchmark` 和 `illegal_e16`。生成的镜像位于对应工作负载的 build 目录。延迟和随机测试的运行日志写入各自的测试目录，历史结果保存在 [tests/results](tests/results/)。

## 参考资料与提交

本仓库仅保留工程源码、补丁、测试与技术文档（答辩演示文稿、录屏视频及历史提交归档包保存在本地，不纳入代码仓库）。

- [官方赛题与评审要求](reference/官方赛题与评审要求.md)
- [作品提交流程指南](reference/作品提交流程指南.md)（按指南加密后同步至 [XiangShanLab](https://github.com/OpenXiangShan/XiangShanLab)）
