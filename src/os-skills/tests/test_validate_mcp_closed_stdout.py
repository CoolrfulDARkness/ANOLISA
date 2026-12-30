#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""validate_mcp.py reports a failed stdout write instead of exiting 120."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ai/setup-mcp/scripts/validate_mcp.py"


class _BrokenStdout:
    def write(self, data):
        raise BrokenPipeError(32, "Broken pipe")

    def flush(self):
        raise BrokenPipeError(32, "Broken pipe")


def _load():
    spec = importlib.util.spec_from_file_location("validate_mcp_closed", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ValidateMcpClosedStdoutTests(unittest.TestCase):
    def _run_with_broken_stdout(self, module, argv):
        old_stdout, old_stderr = sys.stdout, sys.stderr
        stderr = io.StringIO()
        sys.stdout, sys.stderr = _BrokenStdout(), stderr
        try:
            try:
                module.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
        return code, stderr.getvalue()

    def _assert_reported(self, code, stderr, expected):
        self.assertEqual(code, 1, stderr)
        self.assertIn("error: cannot write " + expected, stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("Exception ignored", stderr)

    def test_usage_write_failure_exits_one(self):
        module = _load()
        with mock.patch.object(sys, "argv", ["validate_mcp.py"]):
            code, stderr = self._run_with_broken_stdout(module, ["validate_mcp.py"])
        self._assert_reported(code, stderr, "usage text")

    def test_check_write_failure_exits_one(self):
        module = _load()
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "openclaw.json"
            config.write_text('{"mcpServers": {}}', encoding="utf-8")
            argv = ["validate_mcp.py", "--check", str(config)]
            with mock.patch.object(sys, "argv", argv):
                code, stderr = self._run_with_broken_stdout(module, argv)
        self._assert_reported(code, stderr, "MCP validation result")

    def test_merge_write_failure_keeps_config_and_reports_one(self):
        module = _load()
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "openclaw.json"
            config.write_text('{"mcpServers": {}}', encoding="utf-8")
            payload = '{"mcpServers": {"demo": {"command": "echo"}}}'
            argv = ["validate_mcp.py", payload, "--merge", str(config)]
            with mock.patch.object(sys, "argv", argv):
                code, stderr = self._run_with_broken_stdout(module, argv)
            saved = json.loads(config.read_text(encoding="utf-8"))
        self._assert_reported(code, stderr, "merged MCP configuration")
        self.assertIn("Written to: " + str(config), stderr)
        self.assertIn("demo", saved["mcpServers"])

    @unittest.skipIf(os.name == "nt", "pipe semantics differ on Windows")
    def test_closed_pipe_exits_one_on_posix(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "openclaw.json"
            config.write_text('{"mcpServers": {}}', encoding="utf-8")
            read_fd, write_fd = os.pipe()
            os.close(read_fd)
            try:
                result = subprocess.run(
                    [sys.executable, "-B", str(SCRIPT), "--check", str(config)],
                    stdout=write_fd,
                    stderr=subprocess.PIPE,
                    timeout=30,
                )
            finally:
                os.close(write_fd)
        stderr = result.stderr.decode("utf-8", "replace")
        self.assertEqual(result.returncode, 1, stderr)
        self.assertIn("error: cannot write MCP validation result", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("Exception ignored", stderr)


if __name__ == "__main__":
    unittest.main()
