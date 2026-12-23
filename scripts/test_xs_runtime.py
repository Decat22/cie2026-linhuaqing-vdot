"""Exercise the shell entry points without a RISC-V toolchain."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest


RUNTIME = Path(__file__).with_name("xs_runtime.sh").resolve()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {
            "HOME": tmp.name, "AM_HOME": tmp.name,
            "PATH": tmp.name + os.pathsep + os.environ["PATH"],
            "XS_IMAGE_OUT": str(self.root / "snapshot.bin"),
        }
        self.script("flock", 'test "$1 $2" = "-x 9" && echo lock >> trace')
        self.script("riscv64-unknown-elf-objdump", """test "$1 $2" = "--no-show-raw-insn --disassemble=main" || exit 2
test "$3" = "test suite/build/app-riscv64-xs.elf" || exit 3
echo '0000000080000256 <main>:'
echo "    80000256:    ${FIRST-addi sp,sp,-208}"
echo "    8000025a:    ${ENABLE-csrs mstatus,a5}"
echo '    8000025e:    csrr t0,vlenb'
exit "${DUMP_RC:-0}" """)
        self.script("make", """echo "make $*" >> trace
test "$1" = -C && test "$2" = "test suite" || exit 2
if test "$5" = clean; then exit "${FAIL_CLEAN:-0}"; fi
mkdir -p "$2/build"
for img in ${IMAGES-app}; do echo "$img" > "$2/build/$img-riscv64-xs.bin"; done""")
        (self.root / "test suite").mkdir()

    def script(self, name, body):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)

    def shell(self, command, **env):
        return subprocess.run(
            ["bash", "-euc", 'source "$1"\n' + command, "runtime", str(RUNTIME)],
            cwd=self.root, env={**self.env, **env}, text=True, capture_output=True)

    def test_clean_and_snapshot(self):
        result = self.shell('xs_build "test suite" Makefile.edge MODEL_IMAGE=1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "trace").read_text().splitlines(), [
            "lock", "make -C test suite -f Makefile.edge clean",
            "make -C test suite -f Makefile.edge ARCH=riscv64-xs "
            "CROSS_COMPILE=riscv64-unknown-elf- MARCH=rv64gcv "
            "CC=riscv64-unknown-elf-gcc -ffreestanding MODEL_IMAGE=1"])
        self.assertEqual((self.root / "snapshot.bin").read_text(), "app\n")

    def test_failed_clean_stops_even_in_conditional(self):
        result = self.shell('xs_build "test suite" Makefile || exit 42', FAIL_CLEAN="1")
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertEqual(len((self.root / "trace").read_text().splitlines()), 2)
        self.assertFalse((self.root / "snapshot.bin").exists())

    def test_vector_entry_checked_before_snapshot(self):
        for env in ({"FIRST": "csrr t0,vlenb"}, {"FIRST": "vsetivli zero,16,e8,m1,ta,ma"},
                    {"FIRST": "csrr a2,vcsr"}, {"ENABLE": "nop"}, {"DUMP_RC": "1"}):
            with self.subTest(env=env):
                result = self.shell('xs_build "test suite" Makefile || exit 42', **env)
                self.assertEqual(result.returncode, 42, result.stderr)
                self.assertFalse((self.root / "snapshot.bin").exists())

    def test_missing_and_ambiguous_images(self):
        for images in ("", "one two"):
            result = self.shell('xs_build "test suite" Makefile', IMAGES=images)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Expected one", result.stderr)
            self.assertFalse((self.root / "snapshot.bin").exists())

    def test_prefers_t4_and_requires_reference(self):
        for name in ("emu", "emu_t4"):
            self.script("xs-env/XiangShan/build/" + name, "exit 1")
        self.assertNotEqual(self.shell("xs_find_runtime").returncode, 0)
        ref = self.root / "xs-env/NEMU/build/riscv64-nemu-interpreter-so"
        ref.parent.mkdir(parents=True)
        ref.touch()
        result = self.shell('xs_find_runtime && echo "$EMU $NEMU_SO"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), f"{self.root}/xs-env/XiangShan/build/emu_t4 {ref}")

    def test_single_thread_propagates_failure(self):
        for marker, code in [("HIT GOOD TRAP", 0), ("HIT BAD TRAP", 1),
                             ("HIT GOOD TRAP at pc = 0xe", 1),
                             ("HIT GOOD TRAP\\nABORT", 1), ("", 1)]:
            self.script("emu", 'printf "Difftest enabled\\n' + marker + '\\n"')
            result = self.shell('EMU=emu NEMU_SO=ref xs_difftest test image.bin test.log')
            self.assertEqual(result.returncode, code, result.stderr)
