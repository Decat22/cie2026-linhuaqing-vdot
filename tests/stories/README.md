# Stories260K 真实权重验证

使用 [TinyLlamas Stories260K](https://huggingface.co/karpathy/tinyllamas/tree/0bd21da7698eaf29a0d7de3992de8a46ef624add/stories260K) 的原始 FP32 权重。参照 [llama2.c](https://github.com/karpathy/llama2.c/blob/350e04fe35433e6d2941dce5a1f53308f87058eb/run.c) 的张量次序、RoPE 和分组查询注意力实现独立 NumPy 参考。两份下载文件均在使用前校验 SHA-256。模型有 5 层、8 个查询头、4 个 KV 头、64 维隐藏状态、172 维前馈层和 512 项词表。

在项目根目录执行以下命令。主机需要 C 编译器、Python 和 NumPy。

```sh
d=$(mktemp -d)
curl -fLsS https://huggingface.co/karpathy/tinyllamas/resolve/0bd21da7698eaf29a0d7de3992de8a46ef624add/stories260K/stories260K.bin -o "$d/stories260K.bin"
curl -fLsS https://raw.githubusercontent.com/karpathy/llama2.c/350e04fe35433e6d2941dce5a1f53308f87058eb/run.c -o "$d/run.c"
python3 -B -m unittest discover -s tests/stories
python3 -B tests/stories/compare_upstream.py "$d/stories260K.bin" "$d/run.c" --steps 128
python3 -B tests/stories/reference.py "$d/stories260K.bin" --steps 128
python3 -B tests/stories/export_step.py "$d/stories260K.bin" tests/stories/step.inc
```

## 主机精度

从 BOS 1 开始，固定执行 128 步贪心解码，不因特殊符号提前终止。FP32 对照覆盖 65,536 个 logits，最大绝对误差为 0.00001789，逐步首选 token 全部相同。W8A8 对线性投影的每行权重和每个输入向量分别按绝对峰值除以 127 定标，最近偶数舍入，INT32 累加后反量化。词嵌入查表、归一化、RoPE、KV 缓存、注意力和激活保留浮点。共享的分类器权重在输出投影时量化。

使用 FP32 生成的相同前缀，W8A8 在第 62、119 步的首选 token 与 FP32 不同，逐步一致率为 126/128，logits RMSE 为 0.13803。独立自由生成在第 62 步首次分叉。此结果衡量单条序列的量化偏差，未评估语料困惑度。[原始记录](../results/stories/host128.txt)包含两条独立生成序列及工具版本。

## 香山投影回放

在已配置 nexus-am 的环境中运行。生成的 step.inc 仅用于此次测试，包含 BOS 前向的 35 个层内投影和分类器的量化输入及预期整数输出。172 行补到 176 行，172 列补到 192 列，按 128 和 64 分块后对结果逐行相加。两个后端复用相同输入和分块。该测试验证投影算术，不计作端到端推理或固定种子四步基准的成绩。

```sh
make -C tests/stories ARCH=riscv64-xs CROSS_COMPILE=riscv64-unknown-elf- MARCH=rv64gcv CC="riscv64-unknown-elf-gcc -ffreestanding"
"$NOOP_HOME/build/emu" -i tests/stories/build/cie2026-stories-riscv64-xs.bin \
    --ram-size=256MB --no-snapshot --diff="$NEMU_HOME/build/riscv64-nemu-interpreter-so"
```

验收要求为进程退出码零、DiffTest 启用、唯一的 STORIES_PROJECTIONS_PASS 36 和 HIT GOOD TRAP，且没有失配。

## 分组量化消融

用同一 BOS 序列的 FP32 前缀生成 512 个位置。上游对照覆盖 262,144 个 logits，最大绝对误差 0.0000310。下表分开列出前 128 步和其后的 384 步。后段沿用同一上下文。各行的 RMSE 对应后段全部 logits。首次分叉前两种模型输入完全相同，因此同前缀首次失配也给出贪心生成首次分叉的位置。

| 量化范围 | 前段首选一致 | 后段首选一致 | 后段 RMSE | 首次分叉 |
| --- | ---: | ---: | ---: | ---: |
| 整行 | 126 | 375 | 0.13302 | 62 |
| 全部按 32 项分组 | 127 | 377 | 0.10169 | 115 |
| 全部按 16 项分组 | 127 | 380 | 0.08837 | 72 |
| 仅下投影按 64 项分组 | 127 | 376 | 0.12023 | 62 |
| 仅下投影按 32 项分组 | 128 | 378 | 0.11057 | 186 |
| 仅下投影按 16 项分组 | 128 | 374 | 0.10655 | 173 |

每个分组独立量化权重和激活，INT32 点积先乘各自尺度，再做 FP32 累加。下投影 K=172，每 32 项分组时末组有 12 个有效元素。相比逐行量化，五层下投影额外需要 5×64×5 个 FP32 权重尺度，共 6,400 字节。第 62 步正确首选的领先值从 −0.017496 变为 +0.001568，差距仍小。全部按 16 项分组的后段误差更低，首处分叉却更早。单条序列上的首处分叉对微小误差敏感。

[逐项记录](../results/stories/ablation512.txt)中的 fp_ 行只把指定投影恢复到 FP32，用于观察误差传播。分组版本暂限主机分析，原香山回放继续采用逐行量化。对分组方案还需测量额外反量化与累加开销。

```sh
python3 -B tests/stories/compare_upstream.py "$d/stories260K.bin" "$d/run.c" --steps 512
python3 -B tests/stories/ablate.py "$d/stories260K.bin"
```
