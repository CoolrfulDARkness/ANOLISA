#!/usr/bin/env python3
"""Regression tests for test-module.sh leading-dash validation and dmesg filtering."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "devops"
    / "kernel-dev"
    / "scripts"
    / "test-module.sh"
)

ROOT_CHECK = re.compile(r'^if \[ "\$EUID" -ne 0 \]; then[ \t]*$', re.MULTILINE)


def _write_exec(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@unittest.skipIf(shutil.which("bash") is None, "bash is required")
class TestKernelDevTestModuleDmesgAndDash(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self.bin_dir = self.tmp / "bin"
        self.bin_dir.mkdir()
        self.commands = self.tmp / "commands.log"
        self.loaded = self.tmp / "loaded"
        self.dmesg_file = self.tmp / "dmesg.txt"
        self.script = self.tmp / "test-module.sh"

        stubs = {
            "insmod": (
                "#!/bin/bash\n"
                f'printf \'insmod:%s\\n\' "$1" >> "{self.commands}"\n'
                f': > "{self.loaded}"\n'
            ),
            "lsmod": (
                "#!/bin/bash\n"
                f'if [ -f "{self.loaded}" ]; then\n'
                '    printf \'%s 16384 0 - Live\\n\' "$KERNEL_TEST_MODULE_NAME"\n'
                "fi\n"
            ),
            "rmmod": (
                "#!/bin/bash\n"
                f'printf \'rmmod:%s\\n\' "$*" >> "{self.commands}"\n'
                f'rm -f "{self.loaded}"\n'
            ),
            "modinfo": (
                "#!/bin/bash\n"
                f'printf \'modinfo:%s\\n\' "$*" >> "{self.commands}"\n'
                "exit 0\n"
            ),
            "dmesg": (
                "#!/bin/bash\n"
                f'if [ -f "{self.dmesg_file}" ]; then cat "{self.dmesg_file}"; fi\n'
            ),
            "sleep": "#!/bin/bash\nexit 0\n",
        }
        for name, body in stubs.items():
            _write_exec(self.bin_dir / name, body)

        source = SCRIPT.read_text(encoding="utf-8")
        unprivileged, count = ROOT_CHECK.subn("if false; then", source)
        self.assertEqual(count, 1, "root check not found in test-module.sh")
        _write_exec(self.script, unprivileged)

    def _run(
        self,
        module_name: str,
        *,
        kernel_name: str | None = None,
        dmesg_lines: list[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if dmesg_lines is not None:
            self.dmesg_file.write_text("\n".join(dmesg_lines) + "\n", encoding="utf-8")
        else:
            self.dmesg_file.unlink(missing_ok=True)
        self.commands.unlink(missing_ok=True)
        self.loaded.unlink(missing_ok=True)

        env = dict(os.environ)
        env["PATH"] = f"{self.bin_dir}{os.pathsep}{env.get('PATH', '/usr/bin:/bin')}"
        env["KERNEL_TEST_MODULE_NAME"] = kernel_name or module_name.replace("-", "_")
        return subprocess.run(
            ["bash", str(self.script), module_name],
            cwd=self.tmp,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_leading_dash_module_names_are_rejected_before_running_commands(self) -> None:
        for bad_name in ("-V", "--help", "-f", "-hello_module"):
            with self.subTest(bad_name=bad_name):
                ko = self.tmp / f"{bad_name}.ko"
                ko.write_bytes(b"")
                self.addCleanup(ko.unlink, missing_ok=True)
                proc = self._run(bad_name)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("Invalid module name", proc.stderr)
                self.assertFalse(self.commands.exists(), "must reject before modinfo/rmmod/insmod")

    def test_dmesg_retains_module_logs_behind_unrelated_bursts(self) -> None:
        (self.tmp / "hello_module.ko").write_bytes(b"")
        dmesg_lines = [
            "[  100.000000] hello_module: init complete",
            *[f"[  101.{i:06d}] kernel: unrelated noise {i}" for i in range(25)],
        ]
        proc = self._run("hello_module", dmesg_lines=dmesg_lines)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("hello_module: init complete", proc.stdout)
        self.assertNotIn("No logs found", proc.stdout)

    def test_dmesg_rejects_prefix_and_suffix_similar_module_names(self) -> None:
        (self.tmp / "hello_module.ko").write_bytes(b"")
        dmesg_lines = [
            "[  100.000000] hello_module2: should not match",
            "[  100.000001] other_hello_module: should not match",
            "[  100.000002] pre-hello_module: should not match",
        ]
        proc = self._run("hello_module", dmesg_lines=dmesg_lines)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("hello_module2", proc.stdout)
        self.assertNotIn("other_hello_module", proc.stdout)
        self.assertNotIn("pre-hello_module", proc.stdout)
        self.assertIn("No logs found", proc.stdout)

    def test_dmesg_matches_normalized_name_for_hyphenated_module(self) -> None:
        (self.tmp / "hello-module.ko").write_bytes(b"")
        dmesg_lines = [
            "[  100.000000] hello_module: loaded via normalized kernel name",
            *[f"[  101.{i:06d}] kernel: unrelated noise {i}" for i in range(15)],
        ]
        proc = self._run(
            "hello-module",
            kernel_name="hello_module",
            dmesg_lines=dmesg_lines,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("hello_module: loaded via normalized kernel name", proc.stdout)
        self.assertNotIn("No logs found", proc.stdout)

    def test_dmesg_caps_step6_at_10_lines_and_step10_at_5_lines(self) -> None:
        (self.tmp / "hello_module.ko").write_bytes(b"")
        dmesg_lines = [
            f"[  100.{i:06d}] hello_module: entry-{i:02d}" for i in range(1, 16)
        ]
        proc = self._run("hello_module", dmesg_lines=dmesg_lines)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        step6 = proc.stdout.split("Step 6: Kernel Logs (dmesg)", 1)[1].split(
            "Step 7:", 1
        )[0]
        step10 = proc.stdout.split("Step 10: Final Kernel Logs", 1)[1].split(
            "Test Complete!", 1
        )[0]

        step6_entries = re.findall(r"entry-\d\d", step6)
        step10_entries = re.findall(r"entry-\d\d", step10)
        self.assertEqual(step6_entries, [f"entry-{i:02d}" for i in range(6, 16)])
        self.assertEqual(step10_entries, [f"entry-{i:02d}" for i in range(11, 16)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
