# 复现指南

本文件是**唯一入口**。按它一步步做，可以从零复现本仓库的全部结论。

如果你只有 5 分钟，跳到 §6「最小验证集」。

---

## 0. 环境

| 项 | 值 |
|---|---|
| 宿主 | Ubuntu 24.04.4 LTS，8 核，15 GiB（`01_phase1/environment/environment_info.txt`） |
| 香山 | Kunminghu V2（V2 分支），Chisel + Mill |
| NEMU | 随香山，含本项目 vdot 参考模型 patch |
| 工具链 | `riscv64-unknown-elf-*`（xs 配置） |
| 波形 | FST + GTKWave |
| 综合 | Yosys 0.70（`pip install yowasp-yosys`） |

```bash
export AM_HOME=$PWD/nexus-am
export NEMU_HOME=$PWD/NEMU
source ./env.sh
```

---

## 1. 阶段一：环境部署与 vadd.vv 执行分析

```bash
# 构建 RTL 仿真器
make verilog -j$(nproc)          # 日志见 01_phase1/logs/
make emu -j$(nproc)

# hello world（NEMU DiffTest）
cd nexus-am/apps/hello && make ARCH=riscv64-xs
$SHAN/build/emu -i build/hello-riscv64-xs.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch

# vadd.vv 向量加法 + DiffTest
cd nexus-am/apps/cie2026-vadd && make ARCH=riscv64-xs
$SHAN/build/emu -i build/cie2026-vadd-riscv64-xs.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch
```

**证据**：
- `01_phase1/runtime/02_cie2026_hello_difftest_SUCCESS.log`
- `01_phase1/runtime/03_cie2026_vadd_difftest_SUCCESS.log`
- `01_phase1/runtime/05_vadd_commit_trace.log:280-287` —— 8 条连续提交，`idx 06b→072`
- `01_phase1/vadd_execution_walkthrough.md` —— 反汇编 / 提交轨迹 / 波形三方交叉验证

**注意**：`01_phase1/vadd_objdump.txt` 是从 tar 里恢复的最终构建产物。若你自己重新编译，地址会不同，属正常。

---

## 2. 阶段二：vdot.vv RTL 实现

### 2.1 打补丁

```bash
cd $SHAN
git apply /path/to/02_phase2/rtl/baseline_to_official8.patch
```

补丁涉及三个文件：

| 文件 | 改动 |
|---|---|
| `backend/decode/VDotType.scala` | 新增 `VDotType.vdot = BitPat("b011100000")` |
| `backend/decode/VecDecoder.scala` | 新增 `VDOT_VV = BitPat("b0000001??????????000?????0001011")` |
| `backend/fu/wrapper/VIMacU.scala` | 三级平衡归约树 + 写回旁路 Mux |

### 2.2 重新构建

```bash
make emu -j$(nproc)
```

### 2.3 功能测试

```bash
cd nexus-am/apps/cie2026-vdot
make ARCH=riscv64-xs
$SHAN/build/emu -i build/cie2026-vdot-riscv64-xs.bin --no-diff --batch
```

（Phase2 用 `--no-diff`：此时 NEMU 还没有 vdot 参考模型，属于阶段划分，见 `02_phase2/Phase2_VDOT_Design_and_Verification.txt` 末尾的 `PHASE2_DIFFTEST_POLICY_NOTE`。）

**证据**：
- `02_phase2/tests/results/positive_run.log` / `negative_run.log` / `boundary_run.log`
- `02_phase2/tests/results/rvv_vadd_regression.log` —— 确认新增 RTL 未破坏标准 RVV
- `02_phase2/objdump/vdot_official8_objdump.txt` —— `0x0294050b` 反汇编佐证
- `02_phase2/wave/*.png` —— 三张 GTKWave 截图

### 2.4 波形复现（可选）

```bash
$SHAN/build/emu -i build/cie2026-vdot-riscv64-xs.bin --no-diff --batch \
    --dump-wave --wave-path=vdot.fst --wave-start=10000 --wave-end=12000
```

FST 的 SHA256 见 `02_phase2/wave/vdot_official8_fst.sha256`。**FST 本身不入库**（22.8 MB 二进制），但截图与关键信号的扫描记录都在 `02_phase2/wave/`。

---

## 3. 阶段三：NEMU 协同仿真

### 3.1 给 NEMU 打参考模型补丁

```bash
cd $NEMU_HOME
git apply /path/to/03_phase3/nemu/NEMU_PHASE3_VDOT_FINAL.patch
make -j$(nproc)        # 产出 build/riscv64-nemu-interpreter-so
```

### 3.2 合法 / 非法用例的 DiffTest

```bash
cd nexus-am/apps/cie2026-vdot
for t in positive negative boundary; do
  $SHAN/build/emu -i build/cie2026-vdot-$t-riscv64-xs.bin \
      --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch
done

# 非法 SEW（e16）应触发 illegalInstr，且 mtval=0
cd ../cie2026-vdot-illegal-e16
$SHAN/build/emu -i build/*.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch
```

**证据**：`03_phase3/cosim/STEP5D…STEP5V*.log`，共 6 类合法输入 + 1 类非法指令。

**mtval 这块的坑值得单独看**：`STEP5I_MTVAL_PROVENANCE_AUDIT.log` 记录了根因 —— NEMU 的 `cpu-exec.c` 在 `longjmp` 后会从 `prev_s->isa.instr.val` 恢复 `cpu.instr`，所以改 `cpu.instr` 无效，必须改 `s->isa.instr.val`。

---

## 4. 阶段三：RVV 等价基线

```bash
cd nexus-am/apps/cie2026-vdot-baseline
make ARCH=riscv64-xs
$SHAN/build/emu -i build/cie2026-rvv-vdot-baseline-riscv64-xs.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch
```

基线序列（数学等价，不用自定义指令）：

```asm
vwmul.vv    v10, v8, v9      # 8 个 INT8×INT8 -> 8 个 INT16
vsetivli    zero, 8, e16, m1, ta, ma
vmv.v.i     v12, 0
vwredsum.vs v14, v10, v12    # 8 个 INT16 -> 1 个 INT32
```

**证据**：`03_phase3/baseline/STEP6D_RVV_BASELINE_DIFFTEST.log`、`STEP6G_RVV_BASELINE_DIFFTEST_FIXED.log`。`STEP6E` 记录了 vector-enable 的根因排查。

---

## 5. 阶段三：性能与延迟

### 5.1 吞吐（已完成，有数据）

```bash
cd nexus-am/apps/cie2026-vdot-perf
make ARCH=riscv64-xs
$SHAN/build/emu -i build/cie2026-vdot-perf-riscv64-xs.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch
```

**结果**：`03_phase3/perf/STEP7D_PERFORMANCE_SAMPLES.csv`，5 个样本：

```
custom_compute   : 269 / 269 / 268 / 269 / 268 cycles  (256 次运算)
baseline_compute : 1283 ×5
compute_speedup  : 4.769517
e2e_speedup      : 1.432995
```

### 5.2 延迟（第二轮新增，见 §7）

---

## 6. 最小验证集（5 分钟）

只想确认「这东西是活的」，跑这三条：

```bash
# 1. 功能正确
cd nexus-am/apps/cie2026-vdot && make ARCH=riscv64-xs && \
$SHAN/build/emu -i build/cie2026-vdot-riscv64-xs.bin --no-diff --batch | tail -5
# 期望：VDOT_OFFICIAL_8TERM_ALL_PASS / HIT GOOD TRAP

# 2. 不破坏原有指令
$SHAN/build/emu -i build/cie2026-vdot-riscv64-xs.bin \
    --diff=$SHAN/build/riscv64-nemu-interpreter-so --batch | grep TRAP
# 期望：HIT GOOD TRAP

# 3. 综合可复现
cd docs/synthesis && ./run_synth.sh vdot_unit
# 期望：vdot_unit|cells=3736|path=45
```

---

## 7. 第二轮新增实验（选做，能加分）

| 实验 | 目录 | 命令 | 产出 |
|---|---|---|---|
| 单指令延迟 | `03_phase3/latency/` | `./run_latency.sh` | `STEP8A_LATENCY_SUMMARY.txt` |
| 随机化测试 | `03_phase3/tests/random/` | `./run_random.sh 256` | `STEP8B_RANDOM_SUMMARY.txt` |
| 工艺库综合 | `docs/synthesis/` | `./run_synth_lib.sh <lib>` | `SYNTHESIS_LIB_RESULT.txt` |

三个脚本都在缺少前置条件时会明确报错并提示缺什么，不会静默失败。

---

## 8. 已知的不可复现项

| 项 | 原因 |
|---|---|
| FST 波形 | 22.8 MB 二进制，不入库。截图 + SHA256 + 信号扫描记录在 `02_phase2/wave/` |
| `build/emu` | 278 MB 构建产物，不入库 |
| `.so` / `.elf` / `.bin` | 构建产物，入 `.gitignore` |
| `my_submission.txt` | 提交用明文，含个人信息，故意不入库 |

## 9. 校验

```bash
# 全树 SHA256
sha256sum -c CHECKSUMS_FINAL_ACTIVE_TREE.txt

# 分阶段
sha256sum -c CHECKSUMS_PHASE1_PHASE2.txt
sha256sum -c CHECKSUMS_PHASE3_TECHNICAL_FINAL.txt
```

仓库带 `.gitattributes`（`* -text`），保证 Linux 与 Windows 检出的字节一致，所以上面三条在任一平台都应全 PASS。
