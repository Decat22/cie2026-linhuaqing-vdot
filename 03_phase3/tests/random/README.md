# Phase3.5 随机化功能测试

## 为什么加这一项

Phase2 的功能测试是 6 个手工构造的用例（正数 / 负数 / 最大正 / 最大负 / 混合 / 高半区 poison）。这 6 个用例覆盖了**算术边界**，但覆盖不了**随机组合**。共乘加结构的错误（进位链截断、符号扩展方向、元素顺序错位）往往只在特定组合下暴露。

这一项把用例扩展成可控数量的随机向量，并且一次检查两件事：

1. `vd[31:0]` 是否等于参考模型
2. `vd[127:32]` 是否全部为零

第 2 条是原「高半区忽略」单用例的随机化扩展：每组高 8 字节都是随机非零 poison，任何误用高 8 字节、或忘记清零高 96 位的实现都会被抓住。

## 文件

| 文件 | 作用 |
|---|---|
| `gen_cases.py` | 生成器。确定性 PRNG，给定 seed 可完全复现 |
| `random_cases.h` | 生成的测试向量（头文件，随二进制编译进去） |
| `main_random.c` | 逐组调用 `vdot_i8` 并比对 |
| `vdot.S` | 指令封装，与 Phase2 完全相同 |
| `run_random.sh` | 一条命令完成 生成 → 构建 → 运行 → 汇总 |

## 参考模型

`gen_cases.py` 里的 `model()` 与 NEMU patch
(`03_phase3/nemu/NEMU_PHASE3_VDOT_FINAL.patch` 中 `def_EHelper(cie2026_vdot_vv)`) 逐字节等价：

```c
int32_t sum = 0;
for (int i = 0; i < 8; i++)
    sum += (int32_t)(int8_t)a[i] * (int32_t)(int8_t)b[i];
```

位宽安全性：`|sum| <= 8 * 128 * 128 = 131072 < 2^31`，int32 累加不溢出，所以 Python 的大整数结果与 C 的 int32 结果**必然一致**，不存在语言间语义差异。

## 用法

```bash
cd 03_phase3/tests/random

# 默认 256 组
./run_random.sh

# 自定义
./run_random.sh 512 12345
```

## 判据

```
RESULT_MISMATCH_COUNT=0
UPPER_NOT_CLEARED_COUNT=0
RANDOM_ALL_PASS_256_OF_256
RANDOM_TEST_VERDICT=PASS
```

## 与 DiffTest 的关系

`run_random.sh` 通过 `--diff` 挂上 NEMU，所以每一组用例同时受**两重检查**：

- NEMU 与 RTL 的逐指令联合仿真（架构级）
- `main_random.c` 里的显式数值比对（用例级，能打印出具体是第几组、输入是什么）

两者都通过才判 PASS。

## 可扩展

把 `CASE_COUNT` 提到 1024 / 4096 只是编译时间和仿真时间的增加，不需改任何代码。`STEP8B_RANDOM_GENERATE.log` 会记录该批用例集的 SHA256，便于事后核对「这个结果对应的是哪一批向量」。
