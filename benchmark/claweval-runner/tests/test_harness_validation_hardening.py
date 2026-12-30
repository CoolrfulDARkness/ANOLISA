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

"""Regression tests for YAML, plugin-doctor and task-discovery validation."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from ce_runner import preflight, run_task
from ce_runner.yaml_validation import DuplicateKeyError, load_yaml_unique


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return subprocess.CompletedProcess(
        args=[], returncode=returncode, stdout=stdout, stderr=stderr
    )


@pytest.mark.parametrize("text", ["1: x\n", "true: x\n"])
def test_yaml_non_string_keys_are_rejected(text: str) -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match="string key"):
        load_yaml_unique(text)


def test_yaml_duplicate_merge_keys_are_rejected() -> None:
    text = "base: &a\n  x: 1\nother: &b\n  y: 2\nt: {<<: *a, <<: *b}\n"
    with pytest.raises(DuplicateKeyError, match="<<"):
        load_yaml_unique(text)


def test_yaml_merge_override_and_quoted_key_still_work() -> None:
    text = "base: &a\n  x: 1\nt: {<<: *a, x: 2}\nquoted: {\"<<\": 3}\n"
    assert load_yaml_unique(text) == {
        "base": {"x": 1},
        "t": {"x": 2},
        "quoted": {"<<": 3},
    }


def test_yaml_recursive_alias_is_rejected() -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match="recursive"):
        load_yaml_unique("a: &x\n  b: *x\n")


def test_yaml_deep_nesting_raises_yaml_error() -> None:
    with pytest.raises(yaml.YAMLError):
        load_yaml_unique("[" * 2000 + "]" * 2000)


@pytest.mark.parametrize("text", ["a: !!bool maybe\n", "a: !!int abc\n"])
def test_yaml_malformed_explicit_tag_raises_yaml_error(text: str) -> None:
    with pytest.raises(yaml.constructor.ConstructorError, match="invalid scalar"):
        load_yaml_unique(text)


def test_yaml_duplicate_key_still_rejected() -> None:
    with pytest.raises(DuplicateKeyError, match="'a'"):
        load_yaml_unique("a: 1\na: 2\n")


def test_plugin_error_without_message_is_reported() -> None:
    out = "Plugin errors:\n- foo [load]:\n"
    with patch.object(preflight.subprocess, "run", return_value=_completed(stdout=out)):
        errs = preflight.check_openclaw_plugins()
    assert len(errs) == 1 and "foo" in errs[0]


def test_zero_plugin_error_count_is_healthy() -> None:
    out = "Plugin errors: 0\nNo plugin issues detected.\n"
    with patch.object(preflight.subprocess, "run", return_value=_completed(stdout=out)):
        assert preflight.check_openclaw_plugins() == []


def test_c1_escape_sequences_do_not_hide_plugin_errors() -> None:
    out = "\x9b31m- foo [load]: boom\x1b[0m\n"
    with patch.object(preflight.subprocess, "run", return_value=_completed(stdout=out)):
        errs = preflight.check_openclaw_plugins()
    assert len(errs) == 1 and "foo" in errs[0]


def test_docker_whitespace_stderr_keeps_stdout_diagnostic() -> None:
    proc = _completed(stderr="\n", stdout="Cannot connect to the Docker daemon\n", returncode=1)
    with patch.object(preflight.subprocess, "run", return_value=proc):
        errs = preflight.check_docker()
    assert len(errs) == 1 and "Cannot connect to the Docker daemon" in errs[0]


@pytest.mark.parametrize(
    "manifest", ["tags: [general\n", "- general\n- other\n", "tags: [general]\na: !!bool maybe\n"]
)
def test_tag_filter_reports_invalid_task_yaml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], manifest: str
) -> None:
    task = tmp_path / "tasks" / "T001"
    task.mkdir(parents=True)
    (task / "task.yaml").write_text(manifest, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        run_task.discover_tasks(str(tmp_path / "tasks"), tag="general")
    assert exc.value.code == 1
    assert "Invalid task YAML" in capsys.readouterr().out
