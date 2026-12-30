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

"""CLI helper scripts must reject abbreviated long options."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1]
SCRIPTS = RUNNER / "scripts"


def run_cli(script: str, *args: str, tmp_path: Path) -> subprocess.CompletedProcess:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = dict(os.environ, HOME=str(home), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPTS / script), *args],
        cwd=str(RUNNER),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("list_tasks.py", ["--form", "names"]),
        ("list_tasks.py", ["--diff", "hard"]),
        ("summarize_results.py", ["--form", "table"]),
        ("summarize_results.py", ["--in", "missing.json"]),
        ("check_openclaw_env.py", ["--fi"]),
        ("generate_trial_reports.py", ["--no-l"]),
        ("generate_trial_reports.py", ["--judge-m", "m1"]),
    ],
)
def test_abbreviated_long_options_are_rejected(script, args, tmp_path):
    result = run_cli(script, *args, tmp_path=tmp_path)
    assert result.returncode == 2, result.stderr
    assert "unrecognized arguments" in result.stderr
    assert args[0] in result.stderr
    assert "Traceback" not in result.stderr


def test_check_openclaw_env_abbreviation_does_not_clean_up(tmp_path):
    result = run_cli("check_openclaw_env.py", "--fi", tmp_path=tmp_path)
    assert result.returncode == 2
    assert "unrecognized arguments: --fi" in result.stderr
    assert "Cleanup" not in result.stdout
    assert "Cleanup" not in result.stderr


def test_full_option_names_still_work(tmp_path):
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    result = run_cli(
        "list_tasks.py", "--format", "names", "--tasks-dir", str(tasks), tmp_path=tmp_path
    )
    assert result.returncode == 0, result.stderr
    for script in (
        "list_tasks.py",
        "summarize_results.py",
        "check_openclaw_env.py",
        "generate_trial_reports.py",
    ):
        help_result = run_cli(script, "--help", tmp_path=tmp_path)
        assert help_result.returncode == 0, help_result.stderr
        assert "usage:" in help_result.stdout
