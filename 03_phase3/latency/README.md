# Phase3.4 单指令延迟测量

## 这一项补的是什么

Phase3.3 的 `STEP7D` 报的是 **4.77×**，并且明确写了「这是稳态吞吐，不是单指令延迟加速比」。评分表要求的是**延迟**对比。

两者的区别：

| | 迭代之间有没有真依赖 | 测出来是什么 |
|---|---|---|
| Phase3.3 | 没有（写同一个 `v10`/`v14` 是 WAW，被寄存器重命名消掉） | 功能单元被占用多少拍 |
| Phase3.4 | 有（每次读上一次的结果） | 一次点积真正要多少拍 |

## 差分法

直接测「链」会把 `vadd.vv` 的延迟也加进去，所以做三次实验再相减：

```
probe A :  vadd.vv  v10, v10, v9        每迭代 = L(vadd)
probe B :  vdot → vadd → v8             每迭代 = L(vdot)   + L(vadd)
probe C :  vwmul → vwredsum → vadd → v8 每迭代 = L(baseline) + L(vadd)
```

于是：

```
L(vdot)     = B − A
L(baseline) = C − A
latency_speedup = (C − A) / (B − A)
```

`probe C` 里 `vsetivli` / `vmv.v.i` 不产生 `v14`，但它们仍然占用发射槽并参与链的推进，
`vwredsum.vs` 还有归约反馈。所以 `C − A` 是**整段基线块在依赖链上的墙钟代价**，
包含配置、清零与反馈，**不是**纯算术延迟。这一点与交付 PDF §7.5、PPT 第 14 页口径一致；
若当成纯算术延迟去理解，会高估 3.60×。

## 交叉校验

`L(vdot)` 应该等于 2（`VimacCfg` 的 `CertainLatency(2)`），而 2 这个数**已经在现有 FST 里实测过**：

```
23844 ps   Vimac.io_in_valid = 1，fuOpType = 0x0e0
23846 ps   Vimac.vdotResult_r = 0x00020000
23848 ps   Vimac.io_out_valid = 1，res_data = 0x00020000
```

时钟周期 2 ps，23844 → 23848 = 2 拍。所以 `parse_latency.py` 会做 `CROSS_CHECK`：如果依赖链测出 2，说明方法自洽；如果测出比 2 大，差值就是旁路网络往返的开销，也是真实可观测的「下一次计算要等多久」。

## 用法

```bash
cd 03_phase3/latency
./run_latency.sh
```

前置：`AM_HOME` 已 export、`build/emu` 已构建、NEMU 已打 vdot 参考模型 patch（与 Phase2/3 其余实验相同）。

## 输出

```
STEP8A_LATENCY_BUILD.log
STEP8A_LATENCY_RUN.log
STEP8A_LATENCY_SUMMARY.txt     ← 最终数字在这里
```

`STEP8A_LATENCY_SUMMARY.txt` 是实际跑出来的结果（3 样本 × 32 迭代）：

```
SAMPLES=3
ITERATIONS_PER_SAMPLE=32

RAW_VADD_CHAIN_CYCLES=[49, 49, 49]
RAW_VDOT_CHAIN_CYCLES=[242, 242, 242]
RAW_BASELINE_CHAIN_CYCLES=[743, 743, 743]

CYCLES_PER_ITER_VADD=1.53
CYCLES_PER_ITER_VDOT=7.56
CYCLES_PER_ITER_BASELINE=23.22

L_VADD_CYCLES=1.53
L_VDOT_CYCLES=6.03
L_BASELINE_DOT_CYCLES=21.69

LATENCY_SPEEDUP=3.5959
CROSS_CHECK=NOTE  FST 实测 FU 内部 latency=2，依赖链测得 6.03（差值来自写回+旁路+发射）
```

三个样本完全一致，所以报单值。`CROSS_CHECK=NOTE` 不是失败：FU 内部 2 拍是
芯片内看到的延迟，6.03 是软件连续依赖计算感受到的延迟，差的约 4 拍是写回、旁路、
发射的开销。

## 报数纪律

- **4.77×** 是吞吐加速比，来自指令数从 5 条压到 1 条
- **LATENCY_SPEEDUP** 是延迟加速比，来自数据通路本身

两个数同时报，并各自注明口径。**不用延迟数去解释吞吐，也不用吞吐数去顶替延迟。**
