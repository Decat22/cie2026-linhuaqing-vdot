import argparse
import fcntl
from pathlib import Path
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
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

    def test_single_wave_and_fallback(self):
        jobs = [batch.parse_job(f"j{i}:{n}=x") for i, n in enumerate(range(70, 62, -1))]
        b = batch.Batch(None, jobs, None, 0, single=Path("emu"), single_max=70)
        queue = [(job, b) for job in jobs]

        def slots(pending, running=()):
            assignments = list(batch.e_placements(pending, running))
            self.assertEqual(len({(j.name, src) for _, (j, src) in assignments}), len(assignments))
            return [slot for slot, _ in assignments]

        self.assertEqual(slots(queue), list(map(str, range(4, 12))))
        self.assertEqual(slots(queue[:3]), ["4-7", "8-11"])
        self.assertEqual(slots(queue[:4]), ["4-7", "8-11"])
        self.assertEqual(slots(queue[:5]), ["4-7", "8", "9", "10", "11"])
        self.assertEqual(slots([(batch.parse_job("long:71=x"), b)] + queue),
                         ["4-7", "8", "9", "10", "11"])
        other = batch.Batch(None, jobs, None, 0)
        assigned = list(batch.e_placements(queue[:4] + [(jobs[0], other)], []))
        self.assertIs(assigned[0][1][1], other)
        self.assertTrue(all(src is b for _, (_, src) in assigned[1:]))
        self.assertEqual(slots([(batch.parse_job("long:71=x"), b)] + queue[:4]),
                         ["4-7", "8", "9", "10", "11"])
        self.assertEqual(slots(queue, [batch.Active(jobs[0], None, "4-7", 0)]),
                         ["8", "9", "10", "11"])
        b.single_max = 0
        self.assertEqual(slots(queue), ["4-7", "8-11"])
        b.single_max, b.single = 70, None
        self.assertEqual(slots(queue), ["4-7", "8-11"])

    def test_single_reservations_and_unknown_jobs(self):
        b = batch.Batch(None, [], None, 0, single=Path("emu"), single_max=70)
        j, unknown = batch.parse_job("j:15=x"), batch.parse_job("unknown=x")
        active = [batch.Active(j, None, "0", 0, b, "4"),
                  batch.Active(j, None, "7", 0, b, "7"),
                  batch.Active(j, None, "8-11", 0, b)]
        self.assertEqual(list(batch.e_placements([(j, b)], active)), [("5", (j, b))])
        self.assertEqual(list(batch.e_placements([(unknown, b)], active)), [])
        self.assertIs(batch.next_for_pcore(active, [], 1, 0), active[2])
        self.assertIsNone(batch.next_for_pcore(active[:2], [], 1, 0))
        with patch.object(batch, "move") as move:
            batch.balance_singles(active[:2], restore=False)
            move.assert_called_once_with(active[1], "1")
            move.reset_mock()
            batch.balance_singles(active[:2], restore=True)
            move.assert_called_once_with(active[0], "4")

    def test_reserve_free_cores_around_external_jobs(self):
        b = batch.Batch(None, [], None, 0, single=Path("emu"), single_max=70)
        pending = [(batch.parse_job(f"j{i}:15=x"), b) for i in range(7)]
        slots = [s for s, _ in batch.e_placements(pending, [], {"5"})]
        self.assertEqual(slots, ["8", "9", "10", "11", "4", "6", "7"])
        b.single_max = 0
        self.assertEqual([s for s, _ in batch.e_placements(pending, [], {"5"})], ["8-11"])
        self.assertEqual(list(batch.e_placements(pending, [], {"4", "9"})), [])
        single = batch.Active(pending[0][0], None, "6", 0, b, "6")
        with patch.object(batch, "move") as move:
            batch.balance_singles([single], restore=False, reserved={"0", "1", "3"})
            move.assert_called_once_with(single, "2")

    @unittest.skipUnless(hasattr(os, "pidfd_open") and set(range(12)) <= os.sched_getaffinity(0),
                         "Linux CPU groups 0-11 required")
    def test_external_pidfds_release_one_group_at_a_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            for name in ("sim_pool", "sim_batch", "check_finals", "start_job"):
                shutil.copy(Path(batch.__file__).with_name(name + ".py"), scripts)
            for name in ("first", "second", "ready"):
                os.mkfifo(root / name)
            gates = {n: os.open(root / n, os.O_RDWR | os.O_NONBLOCK)
                     for n in ("first", "second", "ready")}
            for name in ("first.bin", "second.bin"):
                (root / name).touch()
            emulator = root / "fake"
            emulator.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
name = Path(sys.argv[2]).stem
with open('ready','w') as ready:
    print(name, file=ready)
assert os.read(os.open(name, os.O_RDWR), 1)
print("Difftest enabled")
print("HIT GOOD TRAP")
""")
            emulator.chmod(0o700)
            outside = []
            client = None

            def receive():
                self.assertTrue(select.select([gates["ready"]], [], [], 8)[0])
                return os.read(gates["ready"], 128).decode().strip()

            try:
                for start in (0, 4, 8):
                    p = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                                         stdin=subprocess.PIPE)
                    outside.append(p)
                    os.sched_setaffinity(p.pid, range(start, start+4))
                probe = root / "pgrep"
                probe.write_text("#!/bin/sh\nif mkdir initial 2>/dev/null; then echo reserved >ready; fi\n"
                                 + "echo " + " ".join(str(p.pid) for p in outside) + "\n")
                probe.chmod(0o700)
                env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                           NEMU_SO=str(probe), EMU_T4=str(emulator))
                client = subprocess.Popen([sys.executable, scripts / "sim_batch.py", "--e-cps", "0",
                                           "--single-max", "0", "out", "first:2=first.bin", "second:1=second.bin"],
                                          cwd=root, env=env, stdout=subprocess.PIPE, text=True)
                self.assertEqual(receive(), "reserved")
                self.assertFalse(select.select([gates["ready"]], [], [], 0.25)[0])
                outside[1].communicate(timeout=3)
                self.assertEqual(receive(), "first")
                first = int((root / "out/first.pid").read_text())
                self.assertEqual(os.sched_getaffinity(first), set(range(4, 8)))
                outside[0].communicate(timeout=3)
                self.assertEqual(receive(), "second")
                second = int((root / "out/second.pid").read_text())
                self.assertEqual(os.sched_getaffinity(first), set(range(4)))
                self.assertEqual(os.sched_getaffinity(second), set(range(4, 8)))
                self.assertEqual(os.sched_getaffinity(outside[2].pid), set(range(8, 12)))
                for n in ("first", "second"):
                    os.write(gates[n], b"x")
                result, _ = client.communicate(timeout=8)
                self.assertEqual(client.returncode, 0, result)
                self.assertIn("EXTERNAL cpu=8,9,10,11", result)
                self.assertIsNone(outside[2].poll())
            finally:
                for p in outside:
                    if p.poll() is None:
                        p.communicate(timeout=3)
                for name in ("first", "second"):
                    os.write(gates[name], b"x")
                if client and client.poll() is None:
                    client.communicate(timeout=8)
                for fd in gates.values():
                    os.close(fd)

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

    def test_brief_wait_reports_only_totals_and_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "batch.jobs").write_text("first\nsecond\n")
            batch.publish(out / "batch.started", 1)
            batch.publish(out / "first.verdict", "PASS")
            batch.publish(out / "second.verdict", "FAIL")
            batch.publish(out / "batch.exit", 1)
            (out / "batch.events").write_text(
                "12:03:00 START first\n12:03:01 PASS first\n12:03:02 FAIL second invalid result\n")
            command = [sys.executable, batch.__file__, "--brief", "--wait", str(out)]
            result = subprocess.run(command, text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1)
            summary, failure = result.stdout.splitlines()
            self.assertIn("pass=1/2 exit=1 wall=", summary)
            self.assertEqual(failure, "12:03:02 FAIL second invalid result")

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
    def test_nine_process_pool_yields_p_cores_to_second_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            for name in ("sim_pool", "sim_batch", "check_finals", "start_job"):
                shutil.copy(Path(batch.__file__).with_name(name + ".py"), scripts)
            (root / "pgrep").write_text("#!/bin/sh\nexit 1\n")
            (root / "pgrep").chmod(0o700)
            for exe in ("emu", "emu_t4"):
                path = root / exe
                path.write_text("""#!/usr/bin/env python3
import os, select, sys
from pathlib import Path
name = Path(sys.argv[2]).name
print("Difftest enabled")
print(Path(sys.argv[0]).name, sorted(os.sched_getaffinity(0)))
fd = os.open(name + ".gate", os.O_RDWR)
with open("ready", "w") as ready:
    print(name, file=ready)
assert select.select([fd], [], [], 12)[0] and os.read(fd, 1)
print("HIT GOOD TRAP")
""")
                path.chmod(0o700)
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       EMU_T4=str(root / "emu_t4"), EMU_SINGLE=str(root / "emu"),
                       NEMU_SO=str(root / "pgrep"), XS_SINGLE_MAX="70")
            short = [f"s{i}" for i in range(8)]
            os.mkfifo(root / "ready")
            ready = os.open(root / "ready", os.O_RDWR | os.O_NONBLOCK)
            gates = {}
            children = []

            def start(label, names, cycles):
                for name in names:
                    (root / name).touch()
                    gate = root / (name + ".gate")
                    os.mkfifo(gate)
                    gates[name] = os.open(gate, os.O_RDWR)
                p = subprocess.Popen([sys.executable, scripts / "sim_batch.py", label,
                                      *(f"{name}:{cycles}={name}" for name in names)],
                                     cwd=root, env=env, stdout=subprocess.PIPE, text=True)
                children.append(p)
                found = b""
                deadline = time.monotonic() + 6
                while found.count(b"\n") < len(names):
                    self.assertTrue(select.select([ready], [], [], max(0, deadline - time.monotonic()))[0])
                    found += os.read(ready, 1024)
                self.assertEqual(sorted(found.decode().splitlines()), sorted(names))
                return p

            def cpus(label, name):
                return os.sched_getaffinity(int((root / label / (name + ".pid")).read_text()))

            def finish(p, names):
                for name in names:
                    fd = gates.pop(name)
                    os.write(fd, b"x")
                    os.close(fd)
                result, _ = p.communicate(timeout=6)
                self.assertEqual(p.returncode, 0, result)

            try:
                before = start("before", ["large"], 1000)
                wave = start("wave", short, 70)
                self.assertEqual(cpus("before", "large"), set(range(4)))
                self.assertEqual([cpus("wave", name) for name in short], [{i} for i in range(4, 12)])
                finish(before, ["large"])
                self.assertEqual([cpus("wave", name) for name in short[:4]], [{i} for i in range(4)])
                after = start("after", ["larger"], 2000)
                self.assertEqual(cpus("after", "larger"), set(range(4)))
                self.assertEqual([cpus("wave", name) for name in short], [{i} for i in range(4, 12)])
                finish(wave, short)
                finish(after, ["larger"])
                self.assertIn("emu_t4 [0, 1, 2, 3]", (root / "after/larger.log").read_text())
                for i, name in enumerate(short, 4):
                    self.assertIn(f"emu [{i}]", (root / "wave" / (name + ".log")).read_text())
            finally:
                os.close(ready)
                for fd in gates.values():
                    os.write(fd, b"x")
                    os.close(fd)
                for p in children:
                    if p.poll() is None:
                        p.communicate(timeout=15)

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
