#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Report closed fd 1 in the remaining skill CLIs that guard stdout writes."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
JSON_GET = ROOT / "system-admin/backup-restore/scripts/json_get.py"
ECS_SNAPSHOT_ID = ROOT / "system-admin/backup-restore/scripts/ecs_snapshot_id.py"
CHECK_HEARTBEAT = ROOT / "ai/qwenpaw-usage/scripts/check_heartbeat.py"
DOCKER_PRUNE_PLAN = ROOT / "devops/docker-admin/scripts/docker_prune_plan.py"
SETUP_ENV = ROOT / "others/anolisa-guide/scripts/setup_env.py"

FD1_WRAPPER = (
    "import os, runpy, sys; os.close(1); sys.argv = sys.argv[1:]; "
    "runpy.run_path(sys.argv[0], run_name='__main__')"
)


def run_after_closing_fd1(
    script: Path,
    args: tuple[str, ...] = (),
    payload: bytes | None = None,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    kwargs = {"stdin": subprocess.DEVNULL} if payload is None else {"input": payload}
    return subprocess.run(
        [sys.executable, "-B", "-c", FD1_WRAPPER, str(script), *args],
        cwd=cwd or script.parent,
        capture_output=True,
        env=env,
        timeout=20,
        **kwargs,
    )


def run_closed_before_startup(
    script: Path,
    args: tuple[str, ...] = (),
    payload: bytes | None = None,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    def close_stdout() -> None:
        os.close(1)

    kwargs = {"stdin": subprocess.DEVNULL} if payload is None else {"input": payload}
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=cwd or script.parent,
        capture_output=True,
        preexec_fn=close_stdout,
        env=env,
        timeout=20,
        **kwargs,
    )


def run_captured(
    script: Path,
    args: tuple[str, ...] = (),
    payload: bytes | None = None,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    kwargs = {"stdin": subprocess.DEVNULL} if payload is None else {"input": payload}
    return subprocess.run(
        [sys.executable, "-B", str(script), *args],
        cwd=cwd or script.parent,
        capture_output=True,
        env=env,
        timeout=20,
        **kwargs,
    )


@unittest.skipIf(os.name == "nt", "POSIX descriptor semantics are required")
class Fd1ClosedStdoutSiblingTests(unittest.TestCase):
    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PYTHONDONTWRITEBYTECODE="1",
        )
        self.env.pop("PYTHONUNBUFFERED", None)

    def assert_error(self, result: subprocess.CompletedProcess, what: str) -> None:
        errors = result.stderr.decode("utf-8", "replace")
        self.assertEqual(result.returncode, 1, errors)
        self.assertEqual(errors.count("error: cannot write %s:" % what), 1, errors)
        self.assertNotIn("Traceback", errors)
        self.assertNotIn("Exception ignored", errors)

    def assert_ecs_error(self, result: subprocess.CompletedProcess) -> None:
        errors = result.stderr.decode("utf-8", "replace")
        self.assertEqual(result.returncode, 1, errors)
        self.assertEqual(errors.count("Cannot write the ID to stdout"), 1, errors)
        self.assertNotIn("Traceback", errors)
        self.assertNotIn("Exception ignored", errors)

    def test_fd1_closed_after_startup_reports_once(self) -> None:
        cases = (
            ("usage text", JSON_GET, ("--help",), None, None),
            ("JSON value", JSON_GET, ("a",), b'{"a": 1}', None),
            ("heartbeat report", CHECK_HEARTBEAT, ("--help",), None, None),
            (
                "heartbeat report",
                CHECK_HEARTBEAT,
                ("--working-dir", str(self.root / "missing")),
                None,
                None,
            ),
            ("prune plan", DOCKER_PRUNE_PLAN, ("--help",), None, None),
            ("prune plan", DOCKER_PRUNE_PLAN, ("--until", "24h"), None, None),
            ("environment status", SETUP_ENV, ("--help",), None, self.home),
            ("environment status", SETUP_ENV, ("--check",), None, self.home),
        )
        for what, script, args, payload, cwd in cases:
            with self.subTest(script=script.name, args=args):
                result = run_after_closing_fd1(
                    script,
                    args,
                    payload=payload,
                    env=self.env,
                    cwd=cwd or script.parent,
                )
                self.assert_error(result, what)

        result = run_after_closing_fd1(
            ECS_SNAPSHOT_ID,
            payload=b'{"SnapshotId": "s-abc123"}',
            env=self.env,
        )
        self.assert_ecs_error(result)

    def test_fd1_closed_before_startup_reports_once(self) -> None:
        cases = (
            ("usage text", JSON_GET, ("--help",), None, None),
            ("JSON value", JSON_GET, ("a",), b'{"a": 1}', None),
            ("heartbeat report", CHECK_HEARTBEAT, ("--help",), None, None),
            ("prune plan", DOCKER_PRUNE_PLAN, ("--help",), None, None),
            ("environment status", SETUP_ENV, ("--help",), None, self.home),
        )
        for what, script, args, payload, cwd in cases:
            with self.subTest(script=script.name, args=args):
                result = run_closed_before_startup(
                    script,
                    args,
                    payload=payload,
                    env=self.env,
                    cwd=cwd or script.parent,
                )
                self.assert_error(result, what)

        result = run_closed_before_startup(
            ECS_SNAPSHOT_ID,
            payload=b'{"SnapshotId": "s-abc123"}',
            env=self.env,
        )
        self.assert_ecs_error(result)

    def test_healthy_stdout_still_prints(self) -> None:
        result = run_captured(
            JSON_GET, ("a",), payload=b'{"a": "ok"}', env=self.env
        )
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (0, b"ok\n", b""),
        )

        result = run_captured(
            ECS_SNAPSHOT_ID,
            payload=b'{"SnapshotId": "s-abc123"}',
            env=self.env,
        )
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr),
            (0, b"s-abc123\n", b""),
        )

        result = run_captured(CHECK_HEARTBEAT, ("--help",), env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"usage", result.stdout.lower())
        self.assertEqual(result.stderr, b"")

        result = run_captured(
            DOCKER_PRUNE_PLAN, ("--until", "24h"), env=self.env
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"docker system prune --filter until=24h", result.stdout)
        self.assertEqual(result.stderr, b"")

        result = run_captured(
            SETUP_ENV, ("--help",), env=self.env, cwd=self.home
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"usage", result.stdout.lower())
        self.assertEqual(result.stderr, b"")

    def test_unknown_option_keeps_status_two(self) -> None:
        for script in (CHECK_HEARTBEAT, DOCKER_PRUNE_PLAN, SETUP_ENV):
            cwd = self.home if script is SETUP_ENV else script.parent
            with self.subTest(script=script.name, mode="healthy"):
                result = run_captured(
                    script,
                    ("--definitely-unknown-option",),
                    env=self.env,
                    cwd=cwd,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"usage", result.stderr.lower())

            with self.subTest(script=script.name, mode="closed-fd1"):
                result = run_after_closing_fd1(
                    script,
                    ("--definitely-unknown-option",),
                    env=self.env,
                    cwd=cwd,
                )
                errors = result.stderr.decode("utf-8", "replace")
                self.assertEqual(result.returncode, 2, errors)
                self.assertNotIn("error: cannot write", errors)
                self.assertNotIn("Traceback", errors)
                self.assertNotIn("Exception ignored", errors)


if __name__ == "__main__":
    unittest.main()
