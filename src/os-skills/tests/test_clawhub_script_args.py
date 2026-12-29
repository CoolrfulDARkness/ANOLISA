"""Regression tests for an empty command token in the clawhub wrapper."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "others"
    / "clawhub-skill-mng"
    / "scripts"
    / "clawhub.sh"
)


class ClawhubEmptyCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not SCRIPT.is_file():
            raise unittest.SkipTest("missing script: %s" % SCRIPT)
        cls.bash = shutil.which("bash")
        if not cls.bash:
            raise unittest.SkipTest("bash not available")

    def run_wrapper(self, root: Path, *args: str):
        bindir = root / "bin"
        bindir.mkdir(exist_ok=True)
        log = root / "clawhub.log"
        log.unlink(missing_ok=True)
        clawhub = bindir / "clawhub"
        clawhub.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" "$*" >> "$CLAWHUB_LOG"\n',
            encoding="utf-8",
        )
        clawhub.chmod(0o755)
        env = {
            "PATH": str(bindir) + os.pathsep + os.environ.get("PATH", ""),
            "HOME": str(root),
            "CLAWHUB_LOG": str(log),
            "CLAWHUB_DIR": str(root / "skills"),
            "CLAWHUB_REGISTRY": "https://registry.example",
            "LC_ALL": "C",
            "TERM": "dumb",
        }
        proc = subprocess.run(
            [self.bash, str(SCRIPT), *args],
            cwd=str(root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )
        calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return proc, calls

    def test_empty_command_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc, calls = self.run_wrapper(root, "--dir", str(root), "")
        self.assertEqual(proc.returncode, 2)
        self.assertTrue(proc.stderr.startswith("Usage: clawhub.sh "))
        self.assertEqual(calls, [])

    def test_empty_command_before_subcommand_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc, calls = self.run_wrapper(root, "", "search")
        self.assertEqual(proc.returncode, 2)
        self.assertTrue(proc.stderr.startswith("Usage: clawhub.sh "))
        self.assertEqual(calls, [])

    def test_empty_argument_after_command_is_forwarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc, calls = self.run_wrapper(root, "search", "")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(
            calls,
            [
                "search  --dir %s --registry https://registry.example"
                % (root / "skills")
            ],
        )


if __name__ == "__main__":
    unittest.main()
