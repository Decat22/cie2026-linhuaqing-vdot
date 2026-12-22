# 公开权重与投影核查

[主机记录](../../tests/results/stories/host128.txt)和[复现流程](../../tests/stories/README.md)对应 Stories260K。128 步 FP32 与上游首选 token 一致，量化回放在共同前缀下有 2 次分歧。两种模型的层数、前馈宽度和词表不同，分表记录。

| 指标 | 已验证记录 | 内部目标 |
| --- | ---: | ---: |
| 固定种子四步周期 | 136772 | <90000 |
| 同构建 RVV 对融合 | 226409 / 136772 = 1.66× | 2.5× |
| 16×64 GEMV，原分块 RVV | 638.33 / 275.33 = 2.32× | 3× |
| Stories260K 主机同前缀 top-1 一致率 | 126/128 | 单序列量化对照 |

按原 RVV 周期固定计算，达到 2.5× 需降到 90563 周期或以下。四步严格小于 90000 要求至少节省 46773 周期。

## 配对 DiffTest

[同一调用点的 GEMV](../../tests/tiny_llm/backend_pair.c)交替执行宽归约 RVV 和融合内核，固定矩阵、输入和输出地址。两轮预热后取八组均值。旧分块 RVV 的 2.32× 单独保留，新对照更接近模型实际使用的后端。

| 范围 | 参考平均周期 | 候选平均周期 | 加速比 |
|---|---:|---:|---:|
| [16×64，宽归约对融合](../../tests/results/model/backend_pair/run.log) | 613.625 | 285.375 | 2.1502× |
| [16×128，宽归约对融合](../../tests/results/model/backend_pair/run.log) | 1106.500 | 571.625 | 1.9357× |
| [64 个 INT16 平方和，原版对配对累加](../../tests/results/model/sum_pair/run.log) | 101.750 | 62.625 | 1.6248× |

平方和微测使用一轮预热、八组输入，覆盖全 −32768、全 32767 和尾元素极值。四步共调用 20 次，按均值差估算可节省 782.5 周期。各向量后端可共用此项优化，因此不能用这个估算更新四步加速比。开关为 `RMS_SUM_PAIR=1`。

[Stories260K 回放](../../tests/results/stories/replay/run.log)在两种后端逐项核对了 36 个公开权重投影。整次运行含检查代码共 340933 周期，耗时 2816.361 秒。该数据只用于回放验证。另见[主机 512 步消融](../../tests/results/stories/ablation512.txt)，同前缀 top-1 一致数按行量化为 501/512，分组 16 为 507/512，样本来自单条序列。

在仓库根目录复算：

```bash
python3 tests/tiny_llm/check_kernel_pair.py PAIR tests/results/model/backend_pair/run.{log,exit}
python3 tests/tiny_llm/check_kernel_pair.py SUM_PAIR tests/results/model/sum_pair/run.{log,exit}
python3 tests/stories/check_replay.py tests/results/stories/replay/run.{log,exit}
```
