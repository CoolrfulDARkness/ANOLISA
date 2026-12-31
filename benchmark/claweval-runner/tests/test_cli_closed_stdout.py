# Copyright 2026 Alibaba Cloud
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""ClawEval CLIs report closed stdout instead of exiting 120 at shutdown."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = RUNNER_DIR / "scripts"

HELP_CASES = [
    ("analyze.py", []),
    ("compare_batch_results.py", []),
    ("list_tasks.py", []),
]


def _run_closed_stdout(script: str, *args: str) -> tuple[int, str]:
    """Run a script with a pipe whose read end is already closed."""
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    proc = subprocess.Popen(
        [sys.executable, str(SCRIPTS_DIR / script), *args],
        cwd=RUNNER_DIR,
        stdout=write_fd,
        stderr=subprocess.PIPE,
        close_fds=True,
    )
    os.close(write_fd)
    try:
        _, stderr = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return proc.returncode, stderr.decode("utf-8", "replace")


def _run_captured(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script), *args],
        cwd=RUNNER_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def _assert_closed_stdout_failure(returncode: int, stderr: str) -> None:
    assert returncode == 1, stderr
    assert "error: cannot write output" in stderr
    assert "BrokenPipeError" not in stderr
    assert "Exception ignored" not in stderr
    assert "Traceback" not in stderr


@pytest.mark.parametrize(("script", "args"), HELP_CASES)
def test_help_with_closed_stdout_reports_failure(script: str, args: list[str]) -> None:
    returncode, stderr = _run_closed_stdout(script, *args, "--help")
    _assert_closed_stdout_failure(returncode, stderr)


@pytest.mark.parametrize(("script", "args"), HELP_CASES)
def test_help_with_open_stdout_still_exits_zero(script: str, args: list[str]) -> None:
    result = _run_captured(script, *args, "--help")
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()


@pytest.mark.parametrize(("script", "args"), HELP_CASES)
def test_invalid_option_keeps_argparse_exit_code(script: str, args: list[str]) -> None:
    returncode, stderr = _run_closed_stdout(script, *args, "--definitely-invalid")
    assert returncode == 2, stderr
    assert "usage:" in stderr
    assert "error:" in stderr


def _write_analyze_batch(tmp_path: Path) -> tuple[Path, Path]:
    trace_dir = tmp_path / "batch"
    trace_dir.mkdir()
    (trace_dir / "batch_results.json").write_text(
        json.dumps(
            [
                {
                    "task_id": "T001",
                    "task_name": "T",
                    "difficulty": "easy",
                    "avg_passed": True,
                    "avg_score": 1.0,
                    "trials": [{"trace": "T001_abc.jsonl", "passed": True}],
                }
            ]
        ),
        encoding="utf-8",
    )
    return trace_dir, tmp_path / "results"


def test_analyze_closed_stdout_reports_failure(tmp_path: Path) -> None:
    trace_dir, output_dir = _write_analyze_batch(tmp_path)
    returncode, stderr = _run_closed_stdout(
        "analyze.py", "--trace-dir", str(trace_dir), "--output-dir", str(output_dir)
    )
    _assert_closed_stdout_failure(returncode, stderr)


def test_analyze_open_stdout_still_succeeds(tmp_path: Path) -> None:
    trace_dir, output_dir = _write_analyze_batch(tmp_path)
    result = _run_captured(
        "analyze.py", "--trace-dir", str(trace_dir), "--output-dir", str(output_dir)
    )
    assert result.returncode == 0, result.stderr
    assert "Results saved to:" in result.stdout
    assert (output_dir / "batch" / "report.json").is_file()


def _write_comparison_inputs(tmp_path: Path) -> tuple[Path, Path]:
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    before.write_text(json.dumps([{"task_id": "T001", "avg_passed": False}]), encoding="utf-8")
    after.write_text(json.dumps([{"task_id": "T001", "avg_passed": True}]), encoding="utf-8")
    return before, after


def test_compare_batch_results_closed_stdout_reports_failure(tmp_path: Path) -> None:
    before, after = _write_comparison_inputs(tmp_path)
    returncode, stderr = _run_closed_stdout(
        "compare_batch_results.py", "--baseline", str(before), "--candidate", str(after)
    )
    _assert_closed_stdout_failure(returncode, stderr)


def test_compare_batch_results_open_stdout_still_succeeds(tmp_path: Path) -> None:
    before, after = _write_comparison_inputs(tmp_path)
    result = _run_captured(
        "compare_batch_results.py", "--baseline", str(before), "--candidate", str(after)
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].startswith("task_id,outcome_change")
    assert lines[1].startswith("T001,improved")


def test_list_tasks_closed_stdout_reports_failure(tmp_path: Path) -> None:
    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    returncode, stderr = _run_closed_stdout(
        "list_tasks.py", "--tasks-dir", str(tasks_dir), "--format", "json"
    )
    _assert_closed_stdout_failure(returncode, stderr)


def test_list_tasks_open_stdout_still_succeeds(tmp_path: Path) -> None:
    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    result = _run_captured(
        "list_tasks.py", "--tasks-dir", str(tasks_dir), "--format", "json"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"
