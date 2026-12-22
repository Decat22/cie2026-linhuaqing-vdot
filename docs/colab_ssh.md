# Colab SSH 任务监控

在本机使用已有 CPU High-RAM 会话。命令模式始终带上公钥和远端命令。单个会话同时只保留一个 SSH 通道。需要执行其他命令时，先退出监控，避免重复连接触发限流。

```sh
export PATH="$HOME/.local/bin:$PATH"
colab sessions
python3 scripts/colab_watch.py "$session" --once
python3 scripts/kernel_sources.py /tmp/pairs.tar.gz --step "$step"
colab upload -s "$session" /tmp/pairs.tar.gz /content/pairs.tar.gz
colab upload -s "$session" scripts/start_job.py /content/start_job.py
```

`step` 指向 [Stories 导出文件](../tests/stories/README.md)。只测配对内核时可省略 `--step "$step"`。压缩包包含测试源文件和相对路径引用的头文件、汇编文件。解压到空目录，另行准备 nexus-am、工具链、emu 与 NEMU。以下命令在镜像编译完成后使用，远端路径按实际部署填写。

```sh
colab ssh -s "$session" --identity ~/.ssh/colab-yolo.pub -- \
  'python3 /content/start_job.py /content/sum-01 /content/XiangShan/build/emu -i /content/pairs/tests/tiny_llm/build/cie2026-sum-pair-riscv64-xs.bin --ram-size=256MB --no-snapshot --diff=/content/NEMU/build/riscv64-nemu-interpreter-so'
```

启动器要求新目录，记录 UTC 起止时间、命令、子进程 PID、合并输出和退出码。只传入可公开归档的参数。监控直接使用启动器返回的 emu PID。退出 SSH 后子进程可继续运行，虚拟机被释放后无法继续。

```sh
python3 scripts/colab_watch.py "$session" --root /content/sum-01 --pid "$pid" --exit-file run.exit
```

默认每 30 秒接收一次心跳，首条等待 20 秒，之后最多等待 50 秒。连接中断、超时或启动标识改变时返回 1，并检查 sessions 和 usage。进程非零退出返回 2。PID 消失且未写入退出码、PID 被复用、进程暂停或连续三个间隔 CPU 时间未增加时返回 3。此时检查 run.log 和 launcher.log。CPU 时间增长只能说明占用了算力，死循环也可能持续占用 CPU。监控不会自动重启、重跑或停机。

返回 0 表示进程正常退出。拉回结果后按工作负载独立验收，保留失败日志。

```sh
python3 tests/tiny_llm/check_kernel_pair.py SUM_PAIR sum-01/run.log sum-01/run.exit
python3 tests/tiny_llm/check_kernel_pair.py PAIR backend-01/run.log backend-01/run.exit
python3 tests/stories/check_replay.py stories-01/run.log stories-01/run.exit
```

使用 rclone 备份至独立实验目录，核对归档后仅停止本次会话。

```sh
colab stop -s "$session"
colab sessions
colab usage
```

## 多进程监控

同一虚拟机上的多个 emu 共用一条连接。每个 `--job` 对应独立的 PID 和退出码文件。用启动器返回的 PID，并为每次运行使用新目录。

```sh
python3 scripts/colab_watch.py "$session" --root /content \
  --job "$scores_pid" scores-01/run.exit \
  --job "$acc_pid" acc-01/run.exit
```

每个进程独立检查启动时间和 CPU 时间。全部正常退出后监控返回 0。任一任务异常时监控提前返回，其他仿真继续运行。恢复监控时可只指定剩余任务。

```sh
python3 tests/tiny_llm/check_kernel_pair.py RVV_QK scores-01/run.log scores-01/run.exit
python3 tests/tiny_llm/check_kernel_pair.py ACC_CHAIN acc-01/run.log acc-01/run.exit
```
