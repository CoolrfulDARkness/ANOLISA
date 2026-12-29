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

"""Regression tests for destructive cleanup in scripts/check_openclaw_env.py."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_openclaw_env.py"
_spec = importlib.util.spec_from_file_location("ce_check_env_cleanup_safety", SCRIPT_PATH)
CHECK_ENV = importlib.util.module_from_spec(_spec)
sys.modules["ce_check_env_cleanup_safety"] = CHECK_ENV
_spec.loader.exec_module(CHECK_ENV)


def test_workspace_named_config_and_backups_survive_cleanup(tmp_path: Path) -> None:
    cfg = tmp_path / "workspace-claweval-profile.json"
    cfg.write_text('{"agents": {"list": []}}\n', encoding="utf-8")
    backups = [Path(str(cfg) + suffix) for suffix in (".bak", ".last-good")]
    for backup in backups:
        backup.write_text("{}\n", encoding="utf-8")
    stray = tmp_path / "workspace-claweval-task"
    stray.mkdir()
    assert CHECK_ENV.check_filesystem(cfg) == [f"workspace dir exists: {stray}"]
    assert CHECK_ENV._fix_filesystem(cfg) == [f"removed {stray}"]
    assert cfg.read_text(encoding="utf-8") == '{"agents": {"list": []}}\n'
    assert all(backup.exists() for backup in backups)


@pytest.mark.parametrize(
    ("subdir", "name", "chained"),
    [("agents/claweval-a", "cfg.json", False), ("mcporter", "claw-eval-a.json", True)],
)
def test_config_symlink_targets_are_not_removed(tmp_path: Path, subdir: str, name: str, chained: bool) -> None:
    target = tmp_path / subdir / name
    target.parent.mkdir(parents=True)
    real = tmp_path / "real.json"
    real.write_text('{"x": 1}\n', encoding="utf-8")
    cfg = tmp_path / "openclaw.json"
    try:
        if chained:
            target.symlink_to(real)
        else:
            target.write_text('{"x": 1}\n', encoding="utf-8")
        cfg.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    assert CHECK_ENV.check_filesystem(cfg) == []
    assert CHECK_ENV._fix_filesystem(cfg) == []
    assert target.read_text(encoding="utf-8") == '{"x": 1}\n'
