"""Regression tests for the kernel-dev dmesg filter example."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "devops"
    / "kernel-dev"
    / "examples"
    / "dmesg_filter.sh"
)


class DmesgFilterExampleTests(unittest.TestCase):
    def test_empty_message_is_printed_literally(self) -> None:
        for empty_message in ("-n", "-e", "-ne", "-E"):
            with self.subTest(empty_message=empty_message), tempfile.TemporaryDirectory() as tmpdir:
                root = Path(tmpdir)
                dmesg = root / "dmesg"
                dmesg.write_text(
                    "#!/bin/bash\nprintf '%s\\n' 'unrelated kernel message'\n",
                    encoding="utf-8",
                )
                dmesg.chmod(0o755)

                result = subprocess.run(
                    ["bash", str(SCRIPT), "example_module", "5", empty_message],
                    env={"PATH": f"{root}{os.pathsep}{os.defpath}"},
                    capture_output=True,
                    text=True,
                    check=False,
                )

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"{empty_message}\n")


if __name__ == "__main__":
    unittest.main()
