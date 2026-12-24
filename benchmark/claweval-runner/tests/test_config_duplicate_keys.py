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

"""Regression tests for repeated YAML keys in the standalone config readers."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SECRET = "sk-fixture-secret"
# Each case repeats a key; the numbers are the lines of the repeat and the first use.
DUPLICATES = {
    "section": ("model:\n  api_key: a\nmodel:\n  api_key: b\n", 3, 1),
    "role-field": ("judge:\n  api_key: a\n  api_key: b\n", 3, 2),
    "unrelated-section": (f"other:\n  {SECRET}: {SECRET}\n  {SECRET}: b\n", 3, 2),
    "in-list": ("other:\n  - {a: 1}\n  - {a: 1, b: 2, a: 3}\n", 3, 3),
    "quoted": ('other:\n  key: 1\n  "key": 2\n', 3, 2),
    "same-number": ("other:\n  1: a\n  0x1: b\n", 3, 2),
    "equals-sign": ("other:\n  =: a\n  '=': b\n", 3, 2),
    "beside-merge": ("base: &b {a: 1}\nother:\n  <<: *b\n  a: 2\n  a: 3\n", 5, 4),
}
DISTINCT = {
    "same-key-in-two-sections": "model:\n  timeout: 1\njudge:\n  timeout: 2\n",
    "alias": "model: &m\n  timeout: 20\njudge: *m\n",
    "merge-override": "base: &b\n  enabled: true\njudge:\n  <<: *b\n  enabled: false\n",
    "override-before-merge": "base: &b\n  enabled: true\njudge:\n  enabled: false\n  <<: *b\n",
    "merge-list": "a: &a {x: 1}\nb: &b {x: 2}\nother:\n  <<: [*a, *b]\n  x: 3\n",
    "two-merges": "a: &a {x: 1}\nb: &b {y: 2}\nother:\n  <<: *a\n  <<: *b\n",
    "text-and-number": "other:\n  1: a\n  '1': b\n",
    "null-key": "other:\n  ~: a\n  '': b\n",
}
VALID = (
    "base: &base\n  api_key: sk-judge\n  base_url: https://judge.example/v1\n  model_id: judge-model\n"
    "judge:\n  <<: *base\n  model_id: judge-override\n"
)
DUP_JUDGE = (
    f"judge:\n  api_key: {SECRET}\n  base_url: https://first.example/v1\n  model_id: judge-first\n"
    "judge:\n  api_key: sk-other\n  base_url: https://second.example/v1\n  model_id: judge-second\n"
)


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"dup_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def scripts() -> dict[str, types.ModuleType]:
    return {name: _load_script(name) for name in ("check_api_key", "check_judge_multimodal", "setup_env")}


def _load(module: types.ModuleType, path: Path, text: str):
    loader = getattr(module, "_UniqueKeyLoader", None)
    if loader is not None:
        return yaml.load(text, Loader=loader)
    if hasattr(module, "_load_config_yaml"):
        return module._load_config_yaml(path)
    return module.collect_targets_from_config(path)


@pytest.mark.parametrize("name", ["check_api_key", "check_judge_multimodal", "setup_env"])
@pytest.mark.parametrize(("content", "line", "first"), DUPLICATES.values(), ids=DUPLICATES)
def test_duplicate_key_is_rejected(scripts, tmp_path, name, content, line, first):
    config = tmp_path / "config.yaml"
    config.write_text(content, encoding="utf-8")

    with pytest.raises(yaml.YAMLError) as caught:
        _load(scripts[name], config, content)

    message = str(caught.value)
    assert f"duplicate key at line {line}, column " in message
    assert f"(first used at line {first})" in message
    assert SECRET not in message


@pytest.mark.parametrize("name", ["check_api_key", "check_judge_multimodal", "setup_env"])
@pytest.mark.parametrize("content", DISTINCT.values(), ids=DISTINCT)
def test_other_yaml_loads_as_before(scripts, tmp_path, name, content):
    config = tmp_path / "config.yaml"
    config.write_text(content, encoding="utf-8")

    assert _load(scripts[name], config, content) == yaml.safe_load(content)


def test_check_api_key_cli_rejects_duplicate_key(scripts, tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text(DUP_JUDGE, encoding="utf-8")

    with patch.object(scripts["check_api_key"], "run", side_effect=AssertionError("must not probe")):
        assert scripts["check_api_key"].main(["--config", str(config)]) == 2

    err = capsys.readouterr().err
    assert "Error: invalid config: duplicate key at line 5, column 1 (first used at line 1)" in err
    assert "Traceback" not in err
    assert SECRET not in err
    assert config.read_text(encoding="utf-8") == DUP_JUDGE


def test_check_judge_multimodal_rejects_duplicate_key(scripts, tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text(DUP_JUDGE, encoding="utf-8")

    with pytest.raises(SystemExit) as raised:
        scripts["check_judge_multimodal"]._load_config_yaml(config)

    assert raised.value.code == 1
    out = capsys.readouterr().out
    assert "[ERROR] Failed to load config" in out
    assert "duplicate key at line 5, column 1 (first used at line 1)" in out
    assert SECRET not in out
    assert config.read_text(encoding="utf-8") == DUP_JUDGE


def _check_mode_tree(root: Path, config_yaml: str) -> Path:
    config = root / "openclaw.json"
    config.write_text(
        json.dumps({"gateway": {"port": 18789, "auth": {"token": "fixture"}, "http": {"endpoints": {}}},
                    "agents": {"list": [{"id": "claweval-fixture"}]},
                    "mcp": {"servers": {"claw-eval-fixture": {"command": "x"}}}}),
        encoding="utf-8",
    )
    (root / "workspace-claweval-fixture").mkdir()
    claw_eval = root / "claw-eval"
    (claw_eval / "tasks" / "T001").mkdir(parents=True)
    (claw_eval / "pyproject.toml").write_text("[project]\nname = 'fixture'\n", encoding="utf-8")
    (claw_eval / "tasks" / "T001" / "task.yaml").write_text("task_id: T001\n", encoding="utf-8")
    (claw_eval / "config.yaml").write_text(config_yaml, encoding="utf-8")
    return config


def test_setup_env_check_reports_duplicate_key(scripts, tmp_path, capsys):
    setup_env = scripts["setup_env"]
    config = _check_mode_tree(tmp_path, DUP_JUDGE)
    preflight = types.ModuleType("ce_runner.preflight")
    preflight.check_openclaw_plugins = list
    preflight.check_docker = list
    ce_runner = types.ModuleType("ce_runner")
    ce_runner.preflight = preflight
    with (
        patch.object(setup_env, "check_prerequisites", return_value=([], [])),
        patch.object(setup_env, "_scan_missing_fixtures", return_value={}),
        patch.object(setup_env, "CLAW_EVAL_DIR", tmp_path / "claw-eval"),
        patch.object(setup_env, "CLAW_EVAL_TASKS_DIR", tmp_path / "claw-eval" / "tasks"),
        patch("importlib.import_module", return_value=object()),
        patch.object(shutil, "which", return_value="/usr/bin/fake"),
        patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")),
        patch.object(httpx, "get", return_value=types.SimpleNamespace(status_code=200)),
        patch.dict(sys.modules, {"ce_runner": ce_runner, "ce_runner.preflight": preflight}),
        pytest.raises(SystemExit) as raised,
    ):
        setup_env.run_check_mode(config_path=config)

    assert raised.value.code == 1
    text = capsys.readouterr().out
    assert "Cannot read" in text
    assert "duplicate key at line 5, column 1 (first used at line 1)" in text
    assert SECRET not in text
    assert (tmp_path / "claw-eval" / "config.yaml").read_text(encoding="utf-8") == DUP_JUDGE


def test_valid_config_with_merge_override_still_loads(scripts, tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text(VALID, encoding="utf-8")

    targets = scripts["check_api_key"].collect_targets_from_config(config)
    assert targets == [{"role": "judge", "api_key": "sk-judge",
                        "base_url": "https://judge.example/v1", "model_id": "judge-override"}]
    assert scripts["check_judge_multimodal"]._load_config_yaml(config) == {
        "model": "judge-override", "base_url": "https://judge.example/v1", "api_key": "sk-judge"}
    assert scripts["setup_env"]._load_config_yaml(config) == yaml.safe_load(VALID)
