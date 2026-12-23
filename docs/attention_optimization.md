# 四头注意力打分与 GEMV 调度复测

## 注意力打分

[原始计时记录](../tests/results/attention/scores_run.log)中的每个 QK 行依次为有效缓存长度、原版四次总周期、新版四次总周期。按当前模型的四步生成长度 1–4 汇总，周期由 3099 降到 1539，减少 50.34%。长度 1–8 汇总减少 47.26%。

| 有效位置数 | 原版平均周期 | 新版平均周期 | 加速比 |
| ---: | ---: | ---: | ---: |
| 1 | 111.50 | 59.75 | 1.87× |
| 2 | 187.00 | 72.75 | 2.57× |
| 3 | 226.50 | 108.50 | 2.09× |
| 4 | 249.75 | 143.75 | 1.74× |
| 5 | 297.00 | 161.00 | 1.84× |
| 6 | 336.75 | 184.00 | 1.83× |
| 7 | 373.25 | 207.00 | 1.80× |
| 8 | 432.00 | 230.75 | 1.87× |

[新内核](../tests/tiny_llm/scores.S)在 VLEN=128 上一次加载四个头的查询，将原始 16 字节和滑移后的高半段保留在 v0–v7。每个有效位置读取 64 字节键数据，四条独立的点积链各做一次初始化和一次融合累加。只访问已经填入的缓存前缀。结果按时间、头号写入 INT32 数组。[模型调用点](../tests/tiny_llm/main.c)复用 V 投影结束后空闲的投影缓冲区，保持原右移、归一化和 V 加权逻辑。

[测试程序](../tests/tiny_llm/scores_test.c)让旧的逐头点积和新内核都写出同一布局的原始分数。每个长度先预热，再交替顺序各测四次。长度 0 仅检查空输入行为。每次调用后核对标量结果与输出边界，包含同号和异号极值。测试以 GOOD TRAP 结束。完整模型已交叉编译。计时不含分数缩放、归一化、V 加权和其他模型阶段，不能据此推算端到端生成速度。

## GEMV 调度

沿用[上一轮](gemv_optimization.md)的 16×64 输入和六次交替配对方法。每个候选都和上一轮四行内核在同一个镜像内计时。以下是两个新增扫描的平均周期。

- [八行与高半段时机](../tests/results/gemv_rows/)中，rows0–3 使用八条累加链、两次 32 字节分块，分别为 280、274、277、274 周期。lag1–3 在一、二、三组低半段后开始消费高半段，分别为 301.50、289、280.67 周期。最快的八行方案比对照少 2 周期，instret 从 240 增到 278。
- [细粒度交错](../tests/results/gemv_fine/)中，b 后三位分别表示每批点积数、是否成对加载和是否提前加载第一组权重。b100、b200、b110、b210、b410、b401、b411 分别为 275、275.67、276.83、278.83、276.83、276.33、275.83 周期。b411 将 instret 降到 224，六次中仅一次周期低于原版。

14 个候选均通过，默认四行内核的 [19 组边界用例](../tests/results/gemv_rows/edge_run.log)也通过。候选的周期收益不足 1%，本轮保留原四行调度。默认目标文件在本地 Clang 下逐字节一致。

## 复现

CPU High-RAM 会话使用 nexus-am 1f5522a、原热启动 emu 与 NEMU。加载 xs-env 环境后在仓库根目录执行。每个扫描目录应为新路径。

```bash
bash tests/gemv/sweep.sh /tmp/gemv-rows rows
bash tests/gemv/sweep.sh /tmp/gemv-fine fine
make -C tests/tiny_llm -f Makefile.scores ARCH=riscv64-xs CROSS_COMPILE=riscv64-unknown-elf- MARCH=rv64gcv CC="riscv64-unknown-elf-gcc -ffreestanding"
"$NOOP_HOME/build/emu" -i tests/tiny_llm/build/cie2026-scores-riscv64-xs.bin \
  --ram-size=256MB --no-snapshot --diff="$NEMU_HOME/build/riscv64-nemu-interpreter-so" > /tmp/scores_run.log 2>&1
python3 scripts/check_finals.py /tmp/scores_run.log
```

完整 Linux 回归可用 `RUN_KERNEL_TESTS=1 bash scripts/run_all_linux.sh` 同时运行投影、尾部和打分测试。
