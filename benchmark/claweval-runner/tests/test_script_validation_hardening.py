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

"""Regression tests for report configuration and task index validation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import report_configuration as rc  # noqa: E402
import task_index_map as tim  # noqa: E402


def _write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "report.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_report_config_rejects_non_string_keys(tmp_path: Path) -> None:
    path = _write_config(tmp_path, "1: x\n")
    with pytest.raises(ValueError, match="mapping keys must be strings"):
        rc.resolve_report_configuration(str(path), repository_dir=tmp_path)


@pytest.mark.parametrize("text", ["a: !!bool maybe\n", "a: !!int abc\n", "a: [1\n"])
def test_report_config_reports_invalid_yaml_as_value_error(
    tmp_path: Path, text: str
) -> None:
    path = _write_config(tmp_path, text)
    with pytest.raises(ValueError, match="Invalid report configuration"):
        rc.resolve_report_configuration(str(path), repository_dir=tmp_path)


def test_report_config_rejects_non_string_override(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="judge_model_id must be a string"):
        rc.resolve_report_configuration(None, repository_dir=tmp_path, judge_model=0)


def test_report_config_ignores_blank_overrides(tmp_path: Path) -> None:
    result = rc.resolve_report_configuration(
        None, repository_dir=tmp_path, judge_model=" ", trace_dir=""
    )
    assert result["judge_model_id"] == ""
    assert result["trace_dir"] == str(tmp_path / "claw-eval" / "traces")


def test_task_index_rejects_prefix_with_control_chars(tmp_path: Path) -> None:
    task = tmp_path / "T001_a"
    task.mkdir()
    (task / "task.yaml").write_text("task_id: T001_a\n", encoding="utf-8")
    with pytest.raises(ValueError, match="control characters"):
        tim.scan_task_index(tmp_path, prefix="T\x00")


def test_task_index_cli_rejects_prefix_with_control_chars() -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="control characters"):
        tim._prefix_value("T\x01")
