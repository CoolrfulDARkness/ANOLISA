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

"""Remaining ClawEval scripts must reject abbreviated long options as well.

``argparse.ArgumentParser`` matches unambiguous long-option prefixes by
default. The reporting CLIs covered earlier pass ``allow_abbrev=False``;
the scripts here still accepted prefixes such as ``--conf`` for
``--config``, ``--api`` for ``--api-key`` or ``--out`` for ``--output``.
A typo or a misremembered option name therefore selected a different flag
instead of returning a usage error. In ``configure_model.py`` the prefix
``--config`` even lands on ``--config-dir``, so a caller passing a config
file path silently changes which directory is written.

Each case pins exit status 2 with the ``unrecognized arguments``
diagnostic before the script touches configs, tasks or reports, plus a
control that the documented full option still reaches ``--help``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = RUNNER_DIR / "scripts"


def _clean_env(home: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("OPENCLAW_CONFIG", "MODEL_API_KEY")
    }
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    return env


def _run(script: str, *args: str, home: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script), *args],
        cwd=str(home),
        env=_clean_env(home),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )


class RemainingCliAbbreviatedOptionTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        (self.home / ".openclaw").mkdir(parents=True)
        self.home_config = self.home / ".openclaw" / "openclaw.json"
        self.home_config.write_text("{}", encoding="utf-8")
        self.flat_config = self.root / "openclaw.json"
        self.flat_config.write_text("{}", encoding="utf-8")
        self.empty_tasks = self.root / "tasks"
        self.empty_tasks.mkdir()
        self.config_dir = self.root / "config-dir"
        self.config_dir.mkdir()
        self.baseline = self.root / "baseline.json"
        self.candidate = self.root / "candidate.json"
        self.baseline.write_text("{}", encoding="utf-8")
        self.candidate.write_text("{}", encoding="utf-8")
        self.missing_config = self.root / "missing.yaml"

    def assert_rejected(self, script: str, abbreviation: str, *args: str) -> None:
        result = _run(script, *args, home=self.home)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("unrecognized arguments", result.stderr)
        self.assertIn(abbreviation, result.stderr)

    def assert_help_reached(self, script: str, *args: str) -> None:
        result = _run(script, *args, "--help", home=self.home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("usage:", result.stdout.lower())

    def test_check_openclaw_env_rejects_abbreviated_config(self) -> None:
        self.assert_rejected(
            "check_openclaw_env.py", "--conf", "--conf", str(self.home_config)
        )

    def test_check_openclaw_env_full_config_reaches_help(self) -> None:
        self.assert_help_reached(
            "check_openclaw_env.py", "--config", str(self.home_config)
        )

    def test_configure_openclaw_rejects_abbreviated_config(self) -> None:
        self.assert_rejected(
            "configure_openclaw.py", "--conf", "--conf", str(self.flat_config)
        )

    def test_configure_openclaw_full_config_reaches_help(self) -> None:
        self.assert_help_reached(
            "configure_openclaw.py", "--config", str(self.flat_config)
        )

    def test_configure_model_rejects_abbreviated_api_key(self) -> None:
        self.assert_rejected(
            "configure_model.py",
            "--api",
            "--config-dir",
            str(self.config_dir),
            "--api",
            "sk-test",
            "--non-interactive",
        )
        self.assertFalse((self.config_dir / "config.yaml").exists())

    def test_configure_model_full_api_key_reaches_help(self) -> None:
        self.assert_help_reached("configure_model.py", "--api-key", "sk-test")

    def test_task_index_map_rejects_abbreviated_prefix(self) -> None:
        self.assert_rejected(
            "task_index_map.py",
            "--pre",
            "--pre",
            "T",
            "--tasks-dir",
            str(self.empty_tasks),
        )

    def test_task_index_map_full_prefix_reaches_help(self) -> None:
        self.assert_help_reached("task_index_map.py", "--prefix", "T")

    def test_compare_batch_results_rejects_abbreviated_output(self) -> None:
        self.assert_rejected(
            "compare_batch_results.py",
            "--out",
            "--baseline",
            str(self.baseline),
            "--candidate",
            str(self.candidate),
            "--out",
            str(self.root / "comparison.csv"),
        )

    def test_compare_batch_results_full_output_reaches_help(self) -> None:
        self.assert_help_reached(
            "compare_batch_results.py",
            "--baseline",
            str(self.baseline),
            "--candidate",
            str(self.candidate),
        )

    def test_check_api_key_rejects_abbreviated_config(self) -> None:
        self.assert_rejected(
            "check_api_key.py", "--conf", "--conf", str(self.missing_config)
        )

    def test_check_api_key_full_config_reaches_help(self) -> None:
        self.assert_help_reached(
            "check_api_key.py", "--config", str(self.missing_config)
        )

    def test_check_openclaw_env_short_and_equals_forms_still_work(self) -> None:
        self.assert_help_reached("check_openclaw_env.py", "-c", str(self.home_config))
        self.assert_help_reached("check_openclaw_env.py", f"--config={self.home_config}")

    def test_configure_openclaw_short_and_equals_forms_still_work(self) -> None:
        self.assert_help_reached("configure_openclaw.py", "-c", str(self.flat_config))
        self.assert_help_reached("configure_openclaw.py", f"--config={self.flat_config}")

    def test_check_api_key_equals_form_still_works(self) -> None:
        self.assert_help_reached("check_api_key.py", f"--config={self.missing_config}")

    def test_task_index_map_equals_form_still_works(self) -> None:
        self.assert_help_reached("task_index_map.py", "--prefix=T")


if __name__ == "__main__":
    unittest.main()
