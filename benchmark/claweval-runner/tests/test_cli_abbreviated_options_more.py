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

"""Five more ClawEval runner CLIs must reject abbreviated long options.

argparse accepts unambiguous long-option prefixes by default, so undocumented
forms such as ``--conf`` (for ``--config``), ``--pref`` (for ``--prefix``) or
``--baseli`` (for ``--baseline``) silently selected a documented option. The
parsers of these five ClawEval runner CLIs now set ``allow_abbrev=False``:
only the exact documented spellings are accepted, and prefixes fail argument
parsing with exit status 2 and an ``unrecognized arguments`` diagnostic.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

RUNNER_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = RUNNER_DIR / "scripts"

# Each entry: (script name, script path, documented help args, abbreviated
# argument lists that must be rejected). Every abbreviated invocation is
# side-effect free on both the fixed and the unpatched scripts: the resolved
# option either fails its own input validation or fails reading a missing
# file, so the unpatched scripts never reach a write or network path.
SCRIPTS = [
    (
        "analyze.py",
        SCRIPTS_DIR / "analyze.py",
        ["--config", "x"],
        [
            ["--conf", "x"],
            ["--trace", "x"],
            ["--tasks", "x"],
            ["--out", "x"],
        ],
    ),
    (
        "list_tasks.py",
        SCRIPTS_DIR / "list_tasks.py",
        ["--prefix", "T"],
        [
            ["--pref", "T"],
            ["--form", "json"],
            ["--diff", "1"],
        ],
    ),
    (
        "compare_batch_results.py",
        SCRIPTS_DIR / "compare_batch_results.py",
        ["--baseline", "x", "--candidate", "y"],
        [
            ["--baseline", "x", "--baseli", "y", "--candidate", "z"],
            ["--baseline", "x", "--candidate", "y", "--cand", "z"],
            ["--baseline", "x", "--candidate", "y", "--out", "z"],
        ],
    ),
    (
        "task_index_map.py",
        SCRIPTS_DIR / "task_index_map.py",
        ["--prefix", "T"],
        [
            ["--pref", "T"],
            ["--tasks", "x"],
        ],
    ),
    (
        "configure_openclaw.py",
        SCRIPTS_DIR / "configure_openclaw.py",
        ["--config", "x"],
        [
            ["--conf", "x"],
        ],
    ),
]

ABBREV_CASES = [
    pytest.param(path, arguments, id=f"{name}:{' '.join(arguments)}")
    for name, path, _full, groups in SCRIPTS
    for arguments in groups
]

HELP_CASES = [
    pytest.param(path, full, id=name) for name, path, full, _groups in SCRIPTS
]


def _run(script: Path, workdir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=workdir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


@pytest.mark.parametrize(("script", "arguments"), ABBREV_CASES)
def test_abbreviated_option_is_rejected(
    script: Path, arguments: list[str], tmp_path: Path
) -> None:
    result = _run(script, tmp_path, *arguments)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "unrecognized arguments" in result.stderr, result.stderr
    assert arguments[0] in result.stderr, result.stderr
    assert "usage:" in result.stderr.lower(), result.stderr
    assert list(tmp_path.iterdir()) == [], "abbreviated option created files in cwd"


@pytest.mark.parametrize(("script", "full"), HELP_CASES)
def test_full_option_still_reaches_help(
    script: Path, full: list[str], tmp_path: Path
) -> None:
    result = _run(script, tmp_path, *full, "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "usage:" in result.stdout.lower()
    assert list(tmp_path.iterdir()) == [], "help invocation created files in cwd"
