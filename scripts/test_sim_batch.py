import argparse
import fcntl
from pathlib import Path
import os
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import sim_batch as batch


class BatchTests(unittest.TestCase):
    def test_job_spec(self):
        job = batch.parse_job("case-a:17000=folder with spaces/x.bin")
        self.assertEqual((job.name, job.cycles), ("case-a", 17000))
        self.assertEqual(job.image.name, "x.bin")
        for bad in ("../a=x", "case", "a=", "a:x=abc", "a:0=x", "batch=x"):
            with self.assertRaises(argparse.ArgumentTypeError):
                batch.parse_job(bad)

    def test_largest_remaining_and_priority(self):
        jobs = [batch.parse_job(f"j{i}:{n}=x") for i, n in enumerate([300, 240, 100])]
        running = [batch.Active(jobs[0], None, "4-7", 0),
                   batch.Active(jobs[1], None, "8-11", 8)]
        self.assertIs(batch.next_for_pcore(running, [], 10, 0), running[0])
        self.assertIs(batch.next_for_pcore(running, jobs[2:], 10, 10), running[1])
        self.assertIs(batch.next_for_pcore(running, jobs[2:], 30, 10), jobs[2])
        running[0].slot = "0-3"
        self.assertIsNone(batch.next_for_pcore(running, jobs[2:], 30, 10))

    def test_migrate_all_threads_of_owned_child(self):
        with patch.object(subprocess, "run") as call:
            proc = unittest.mock.Mock(pid=10)
            run = batch.Active(None, proc, "4-7", 0)
            call.return_value.returncode = 0
            self.assertTrue(batch.migrate(run))
            self.assertEqual(call.call_args.args[0], ["taskset", "-acp", "0-3", "10"])
            self.assertEqual(run.slot, "0-3")
            run.slot = "8-11"
            call.return_value.returncode = 1
            proc.poll.return_value = 0
            self.assertFalse(batch.migrate(run))
            self.assertEqual(run.slot, "8-11")
            proc.poll.return_value = None
            with self.assertRaises(RuntimeError):
                batch.migrate(run)

    def test_exit_and_difftest_required(self):
        job = batch.parse_job("j=x")
        log = "Difftest enabled\nHIT GOOD TRAP\ncycleCnt = 10,000, IPC = 1.23"
        self.assertEqual(batch.validate(job, log, 0), "cycles=10,000")
        for bad in (log + "\nABORT", log * 2, log.replace("Difftest", "stub"),
                    log.replace("TRAP", "TRAP at pc = 0x0000000e"),
                    log.replace("GOOD", "BAD"), log + "\nLOGIT_FAIL"):
            with self.assertRaises(ValueError):
                batch.validate(job, bad, 0)
        with self.assertRaises(ValueError):
            batch.validate(job, log, 1)

    def test_aborted_batch_preserves_completed_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            jobs = [batch.parse_job(f"{name}=x") for name in ("done", "queued")]
            batch.publish(out / "done.exit", 0)
            batch.publish(out / "done.verdict", "PASS")
            batch.Batch(out, jobs, out, 0).abort("no slots")
            self.assertEqual((out / "done.verdict").read_text(), "PASS\n")
            self.assertEqual((out / "queued.exit").read_text(), "125\n")
            self.assertEqual((out / "queued.verdict").read_text(), "FAIL\n")
            self.assertEqual((out / "batch.exit").read_text(), "1\n")

    def test_submission_error_records_waitable_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "batch"
            with patch.object(sys, "argv", ["sim_batch", str(out), f"job={sys.executable}"]), \
                    patch.dict(os.environ, EMU_T4=sys.executable, NEMU_SO=sys.executable), \
                    patch.object(os, "pidfd_open", create=True), \
                    patch.object(os, "sched_getaffinity", create=True, return_value=set(range(12))), \
                    patch.object(batch, "submit", side_effect=ConnectionResetError("rejected")):
                self.assertEqual(batch.main(), 1)
            self.assertEqual(batch.wait(out), 1)
            self.assertIn("pool submission: rejected", (out / "batch.events").read_text())
            self.assertEqual((out / "job.verdict").read_text(), "FAIL\n")

    def test_model_backend_and_tokens_required(self):
        job = batch.parse_job("candidate=vdotacc.bin")
        log = ("Difftest enabled\nMODEL_BEGIN 3\nTOKENS 14 31 6 29\n"
               "MODEL_PASS 3 92111 52681\nHIT GOOD TRAP\n")
        self.assertEqual(batch.validate(job, log, 0), "model=92111 instret=52681")
        for bad in (log.replace("BEGIN 3", "BEGIN 1"), log.replace("31 6", "30 6"),
                    log.replace("MODEL_BEGIN", "INVALID"), log.replace("92111", "0")):
            with self.assertRaises(ValueError):
                batch.validate(job, bad, 0)

    def test_kernel_candidate_uses_image_verdict(self):
        job = batch.parse_job("candidate=vdot16.bin")
        log = "Difftest enabled\nVDOT16_PASS projections=11 gate=12 prefixes=9\nHIT GOOD TRAP\n"
        self.assertEqual(batch.validate(job, log, 0), "")
        for bad in (log.replace("gate=12", "gate=4"), log.replace("VDOT16_PASS", "POST_PASS"),
                    log.replace("prefixes=9", "prefixes=8")):
            with self.assertRaises(ValueError):
                batch.validate(job, bad, 0)

    def test_wait_blocks_until_verdict_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (root / "batch.jobs").open("w") as manifest:
                fcntl.flock(manifest, fcntl.LOCK_EX)
                with subprocess.Popen([sys.executable, batch.__file__, "--wait", str(root)],
                                      stdout=subprocess.PIPE, text=True) as waiter:
                    try:
                        with self.assertRaises(subprocess.TimeoutExpired):
                            waiter.wait(timeout=0.2)
                        (root / "batch.events").write_text("FAIL bad\n")
                        batch.publish(root / "batch.exit", 1)
                    finally:
                        fcntl.flock(manifest, fcntl.LOCK_UN)
                    output, _ = waiter.communicate(timeout=5)
                    self.assertEqual((waiter.returncode, output), (1, "FAIL bad\n"))

    @unittest.skipUnless(hasattr(os, "pidfd_open") and set(range(12)) <= os.sched_getaffinity(0),
                         "Linux CPU groups 0-11 required")
    def test_real_linux_threads_and_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            emulator = root / "emulator"
            emulator.write_text("""#!/usr/bin/env python3
import os, sys, time, threading
from pathlib import Path
name = Path(sys.argv[2]).name
print('Difftest enabled')
mask = sorted(os.sched_getaffinity(0))
print('start', mask)
workers = [threading.Thread(target=time.sleep, args=(0.15 if name == 'a' else 0.6,)) for _ in range(3)]
for thread in workers:
    thread.start()
if name == 'b':
    time.sleep(0.42)
    for thread in workers:
        print('worker', sorted(os.sched_getaffinity(thread.native_id)))
for thread in workers:
    thread.join()
if name != 'd':
    print('HIT GOOD TRAP')
""")
            emulator.chmod(0o700)
            jobs = [batch.parse_job(f"{name}:{n}={name}") for name, n in zip("dcba", (1, 2, 3, 4))]
            self.assertEqual(batch.run_batches(emulator, [batch.Batch(root, jobs, root, 0)]), 1)
            for name, first in zip("abc", (0, 4, 8)):
                log = (root / (name + ".log")).read_text()
                self.assertIn(f"start {list(range(first, first+4))}", log)
            self.assertEqual((root / "b.log").read_text().count("worker [0, 1, 2, 3]"), 3)
            events = (root / "batch.events").read_text()
            self.assertIn("MOVE b", events)
            self.assertIn("START d", events)
            self.assertEqual((root / "d.verdict").read_text().strip(), "FAIL")

    @unittest.skipUnless(hasattr(os, "pidfd_open") and set(range(12)) <= os.sched_getaffinity(0),
                         "Linux CPU groups 0-11 required")
    def test_join_live_pool_and_exit_independently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            for script in ("sim_pool", "sim_batch", "sim_monitor", "check_finals", "start_job"):
                shutil.copy(Path(batch.__file__).with_name(script + ".py"), scripts)
            # This isolated test uses sleeping child processes only.
            (root / "pgrep").write_text("#!/bin/sh\nexit 1\n")
            (root / "pgrep").chmod(0o700)
            emulator = root / "fake"
            emulator.write_text("""#!/usr/bin/env python3
import os, sys, time
from pathlib import Path
root = Path(__file__).parent
case = Path(sys.argv[2]).name
print("Difftest enabled")
print("cpus", sorted(os.sched_getaffinity(0)))
if case == "hold":
    with (root / "ready").open("w") as stream:
        stream.write("ready")
    with (root / "release").open("r") as stream:
        stream.read()
else:
    time.sleep(0.5)
if case != "fail":
    print("HIT GOOD TRAP")
""")
            emulator.chmod(0o700)
            for name in ("hold", "fail", "ok"):
                (root / name).touch()
            for name in ("ready", "release"):
                os.mkfifo(root / name)
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       EMU_T4=str(emulator), NEMU_SO=str(root / "ok"))

            def start(out, *jobs):
                return subprocess.Popen([sys.executable, scripts / "sim_batch.py", out, *jobs],
                                        env=env, cwd=root, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True)

            with start("first", "same:100=hold") as first:
                # Readers/writers are synchronized by the two FIFOs.
                ready = os.open(root / "ready", os.O_RDWR | os.O_NONBLOCK)
                try:
                    self.assertTrue(select.select([ready], [], [], 6)[0])
                    self.assertEqual(os.read(ready, 5), b"ready")
                    with start("second", "same:20=fail", "short:10=ok") as second:
                        result, _ = second.communicate(timeout=6)
                        self.assertEqual(second.returncode, 1, result)
                        self.assertIn("cpu=4-7", result)
                        self.assertIn("cpu=8-11", result)
                        self.assertIn("FAIL same", result)
                        self.assertIn("PASS short", result)
                        self.assertIsNone(first.poll())
                        self.assertEqual((root / "first/batch.pid").read_text(),
                                         (root / "second/batch.pid").read_text())
                        self.assertEqual((root / "tests/results/sim-current").resolve(), root / "first")
                    waiter = start("--wait-all", "tests/results/sim-current")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        waiter.wait(timeout=0.2)
                finally:
                    os.close(ready)
                    if first.poll() is None:
                        # Open both ends so a failed fixture cannot block cleanup.
                        release = os.open(root / "release", os.O_RDWR | os.O_NONBLOCK)
                        os.write(release, b"go")
                        os.close(release)
                output, _ = first.communicate(timeout=6)
                self.assertEqual(first.returncode, 0, output)
                summary, _ = waiter.communicate(timeout=6)
                self.assertEqual(waiter.returncode, 0, summary)
                self.assertIn("PASS same", summary)
                self.assertIn("PASS same", output)
                self.assertIn("cpu=0-3", output)
                self.assertEqual((root / "first/batch.exit").read_text(), "0\n")
                self.assertEqual((root / "second/batch.exit").read_text(), "1\n")
