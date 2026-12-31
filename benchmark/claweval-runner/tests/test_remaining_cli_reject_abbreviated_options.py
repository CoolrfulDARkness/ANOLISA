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

"""Remaining ClawEval runner CLIs must reject abbreviated long options."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

RUNNER_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = RUNNER_DIR / "scripts"

ABBREVIATED_CASES = [
    ("check_openclaw_env.py", ["--conf", "x"]),
    ("compare_batch_results.py", ["--baseline", "x", "--candidate", "y", "--out", "z"]),
    ("configure_model.py", ["--conf", "x", "--non-interactive"]),
    ("configure_model.py", ["--api"]),
    ("configure_model.py", ["--base", "https://example.invalid/v1", "--non-interactive"]),
    ("configure_model.py", ["--model", "m", "--non-interactive"]),
    ("configure_model.py", ["--non"]),
    ("list_tasks.py", ["--pre", "T"]),
    ("list_tasks.py", ["--dif", "easy"]),
    ("list_tasks.py", ["--ta", "tag"]),
    ("list_tasks.py", ["--tasks", "x"]),
    ("list_tasks.py", ["--form", "json"]),
]

ABBREVIATED_EQUALS_CASES = [
    ("check_openclaw_env.py", "--conf=x"),
    ("compare_batch_results.py", "--baseline=x --candidate=y --out=z"),
    ("configure_model.py", "--conf=x --non-interactive"),
    ("list_tasks.py", "--pre=T"),
]

FULL_HELP_CASES = [
    ("check_openclaw_env.py", []),
    ("compare_batch_results.py", []),
    ("configure_model.py", []),
    ("list_tasks.py", []),
]

FULL_OPTION_HELP_CASES = [
    ("check_openclaw_env.py", ["--config", "x"]),
    ("compare_batch_results.py", ["--baseline", "x", "--candidate", "y", "--output", "z"]),
    ("configure_model.py", ["--config-dir", "x", "--api-key", "key", "--non-interactive"]),
    ("list_tasks.py", ["--prefix", "T", "--difficulty", "easy", "--format", "json"]),
]

FULL_HELP_OPTIONS = {
    "check_openclaw_env.py": ("--fix", "--config"),
    "compare_batch_results.py": ("--baseline", "--candidate", "--output"),
    "configure_model.py": ("--config-dir", "--api-key", "--non-interactive", "--base-url", "--model-id"),
    "list_tasks.py": ("--prefix", "--difficulty", "--tag", "--tasks-dir", "--format"),
}

ABBREVIATED_AFTER_FULL_CASES = [
    ("check_openclaw_env.py", ["--config", "x", "--hel"]),
    ("compare_batch_results.py", ["--baseline", "x", "--candidate", "y", "--hel"]),
    ("configure_model.py", ["--config-dir", "x", "--hel"]),
    ("list_tasks.py", ["--prefix", "T", "--hel"]),
]

FULL_EQUALS_HELP_CASES = [
    ("check_openclaw_env.py", ["--config=x"]),
    ("compare_batch_results.py", ["--baseline=x", "--candidate=y"]),
    ("configure_model.py", ["--config-dir=x"]),
    ("list_tasks.py", ["--prefix=T"]),
]

UNKNOWN_CASES = [
    ("check_openclaw_env.py", ["--not-a-real-option"]),
    ("compare_batch_results.py", ["--not-a-real-option"]),
    ("configure_model.py", ["--not-a-real-option"]),
    ("list_tasks.py", ["--not-a-real-option"]),
]

SCRIPTS = [
    "check_openclaw_env.py",
    "compare_batch_results.py",
    "configure_model.py",
    "list_tasks.py",
]


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script), *args],
        cwd=RUNNER_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )


@pytest.mark.parametrize(("script", "args"), ABBREVIATED_CASES)
def test_abbreviated_long_option_is_rejected(script: str, args: list[str]) -> None:
    result = _run(script, *args)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "unrecognized arguments" in result.stderr
    assert "usage:" not in result.stdout.lower()


@pytest.mark.parametrize(("script", "arg"), ABBREVIATED_EQUALS_CASES)
def test_abbreviated_equals_form_is_rejected(script: str, arg: str) -> None:
    result = _run(script, *arg.split())
    assert result.returncode == 2, result.stdout + result.stderr
    assert "unrecognized arguments" in result.stderr
    assert "usage:" not in result.stdout.lower()


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("prefix", ["--h", "--he", "--hel"])
def test_help_abbreviations_are_rejected(script: str, prefix: str) -> None:
    result = _run(script, prefix)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "error:" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(("script", "args"), FULL_HELP_CASES)
def test_full_help_still_succeeds(script: str, args: list[str]) -> None:
    result = _run(script, *args, "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout.lower()
    assert "unrecognized arguments" not in result.stderr


@pytest.mark.parametrize(("script", "args"), FULL_OPTION_HELP_CASES)
def test_full_long_options_still_reach_help(script: str, args: list[str]) -> None:
    result = _run(script, *args, "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout.lower()
    assert "unrecognized arguments" not in result.stderr


@pytest.mark.parametrize("script", SCRIPTS)
def test_full_help_lists_documented_long_options(script: str) -> None:
    result = _run(script, "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    for option in FULL_HELP_OPTIONS[script]:
        assert option in result.stdout


@pytest.mark.parametrize("script", SCRIPTS)
def test_short_help_still_succeeds(script: str) -> None:
    result = _run(script, "-h")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout.lower()
    assert "unrecognized arguments" not in result.stderr


@pytest.mark.parametrize(("script", "args"), ABBREVIATED_AFTER_FULL_CASES)
def test_abbreviated_help_after_full_options_is_rejected(script: str, args: list[str]) -> None:
    result = _run(script, *args)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "unrecognized arguments" in result.stderr
    assert "usage:" not in result.stdout.lower()


@pytest.mark.parametrize(("script", "args"), FULL_EQUALS_HELP_CASES)
def test_full_equals_options_still_reach_help(script: str, args: list[str]) -> None:
    result = _run(script, *args, "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout.lower()
    assert "unrecognized arguments" not in result.stderr


@pytest.mark.parametrize(("script", "args"), UNKNOWN_CASES)
def test_unknown_long_option_is_rejected(script: str, args: list[str]) -> None:
    result = _run(script, *args)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "error:" in result.stderr
    assert result.stdout == ""
