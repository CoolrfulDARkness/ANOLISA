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

"""Batch grade fields must be validated the same way by every reader."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SUMMARIZE = SCRIPTS / "summarize_results.py"
COMPARE = SCRIPTS / "compare_batch_results.py"
ANALYZE = SCRIPTS / "analyze.py"


@pytest.fixture()
def formatting(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import report_formatting

    return report_formatting


@pytest.fixture()
def integration(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import run_integration_test

    return run_integration_test


def _run(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=SCRIPTS,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize("field", ["avg_score", "pass_at_1", "pass_hat_k"])
@pytest.mark.parametrize("value", [True, False, "1.5", float("inf"), float("nan"), -1e309])
def test_grade_fields_reject_malformed_scores(formatting, field: str, value: object) -> None:
    task = {"task_id": "A", field: value}
    with pytest.raises(ValueError, match=f"invalid {field} for task 'A'"):
        formatting.validate_task_grade_fields(task)
    with pytest.raises(ValueError, match=f"invalid {field} for task 'A'"):
        formatting.validate_task_grade(task)


def test_overflowing_literal_reaches_grade_validation_as_non_finite(formatting) -> None:
    loaded = formatting.load_batch_results(
        io.StringIO('[{"task_id": "A", "avg_score": 1e999}]')
    )
    with pytest.raises(ValueError, match="invalid avg_score for task 'A'"):
        formatting.validate_task_grade_fields(loaded[0])
    finite = formatting.load_batch_results(
        io.StringIO('[{"task_id": "A", "avg_score": 1e308}]')
    )
    assert finite == [{"task_id": "A", "avg_score": 1e308}]
    formatting.validate_task_grade_fields(finite[0])


def test_grade_fields_accept_archived_whole_average(formatting) -> None:
    formatting.validate_task_grade_fields({"task_id": "A", "avg_score": 1})
    formatting.validate_task_grade_fields(
        {"task_id": "A", "avg_score": 1, "avg_passed": True, "trials": []}
    )
    formatting.validate_task_grade_fields(
        {
            "task_id": "A",
            "avg_score": 0.5,
            "pass_at_1": 0,
            "pass_hat_k": 0.5,
            "avg_passed": False,
        }
    )


@pytest.mark.parametrize("value", [0, 1, 1.0, "true"])
def test_grade_fields_reject_non_boolean_verdict(formatting, value: object) -> None:
    with pytest.raises(ValueError, match="invalid avg_passed for task 'A'"):
        formatting.validate_task_grade_fields(
            {"task_id": "A", "avg_score": 1.0, "avg_passed": value}
        )


def test_task_grade_keeps_consistency_errors(formatting) -> None:
    formatting.validate_task_grade(
        {
            "task_id": "A",
            "avg_score": 1.0,
            "pass_at_1": 1,
            "pass_hat_k": 0.5,
            "avg_passed": True,
            "trials": [{"task_score": 1.0, "passed": True}],
        }
    )
    with pytest.raises(ValueError, match="avg_passed disagrees with avg_score for task 'A'"):
        formatting.validate_task_grade({"task_id": "A", "avg_score": 0.5, "avg_passed": True})
    with pytest.raises(ValueError, match="avg_score disagrees with trials for task 'A'"):
        formatting.validate_task_grade(
            {"task_id": "A", "avg_score": 0.5, "trials": [{"task_score": 1.0}]}
        )


INVALID_ROWS = [
    ('[{"task_id": "A", "avg_score": true, "avg_passed": true}]', "invalid avg_score for task 'A'"),
    ('[{"task_id": "A", "avg_score": "1.5"}]', "invalid avg_score for task 'A'"),
    ('[{"task_id": "A", "avg_score": 1e999}]', "invalid avg_score for task 'A'"),
    (
        '[{"task_id": "A", "avg_score": 1.0, "avg_passed": true, "pass_at_1": "x"}]',
        "invalid pass_at_1 for task 'A'",
    ),
    (
        '[{"task_id": "A", "avg_score": 1.0, "avg_passed": true, "pass_hat_k": true}]',
        "invalid pass_hat_k for task 'A'",
    ),
    (
        '[{"task_id": "A", "avg_score": 1.0, "avg_passed": 1}]',
        "task[0].avg_passed must be a boolean or null",
    ),
]


@pytest.mark.parametrize(("raw", "message"), INVALID_ROWS)
def test_summarize_refuses_malformed_grades(tmp_path: Path, raw: str, message: str) -> None:
    batch = tmp_path / "batch_results.json"
    batch.write_text(raw, encoding="utf-8")
    result = _run(SUMMARIZE, "--input", str(batch))
    assert result.returncode == 1
    assert result.stdout == ""
    assert f"Error: batch_results.json: {message}" in result.stderr


@pytest.mark.parametrize(
    "raw",
    [
        '[{"task_id": "A", "avg_score": true, "avg_passed": true}]',
        '[{"task_id": "A", "avg_score": "1.5"}]',
        '[{"task_id": "A", "avg_score": 1e999}]',
        '[{"task_id": "A", "avg_score": 1.0, "avg_passed": 1}]',
    ],
)
def test_compare_and_summarize_agree_on_invalid_averages(tmp_path: Path, raw: str) -> None:
    batch = tmp_path / "batch_results.json"
    batch.write_text(raw, encoding="utf-8")
    summarized = _run(SUMMARIZE, "--input", str(batch))
    compared = _run(COMPARE, "--baseline", str(batch), "--candidate", str(batch))
    assert summarized.returncode == 1
    assert compared.returncode == 1


def test_summarize_accepts_a_valid_batch(tmp_path: Path) -> None:
    batch = tmp_path / "batch_results.json"
    batch.write_text(
        json.dumps(
            [
                {
                    "task_id": "A",
                    "avg_score": 1.0,
                    "pass_at_1": 1,
                    "pass_hat_k": 0.5,
                    "avg_passed": True,
                    "trials": [{"task_score": 1.0, "passed": True}],
                }
            ]
        ),
        encoding="utf-8",
    )
    result = _run(SUMMARIZE, "--input", str(batch))
    assert result.returncode == 0
    assert "A" in result.stdout


def _write_run(tmp_path: Path, raw: str, summary: dict) -> tuple[Path, Path]:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "batch_results.json").write_text(raw, encoding="utf-8")
    (run_dir / "batch_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    return run_dir, tmp_path / "out"


@pytest.mark.parametrize(
    "raw",
    [
        '[{"task_id": "A", "avg_score": true}]',
        '[{"task_id": "A", "avg_score": "1.5"}]',
        '[{"task_id": "A", "avg_score": 1.0, "pass_at_1": "1"}]',
    ],
)
def test_analyze_checks_grade_fields_without_summary_markers(tmp_path: Path, raw: str) -> None:
    run_dir, output = _write_run(tmp_path, raw, {})
    result = _run(ANALYZE, "-t", str(run_dir), "-o", str(output))
    assert result.returncode == 1
    assert "Error: batch_results.json: invalid " in result.stderr
    assert not output.exists()


def test_analyze_rejects_string_average_without_a_verdict(tmp_path: Path) -> None:
    run_dir, output = _write_run(
        tmp_path,
        '[{"task_id": "A", "avg_score": "1.5"}]',
        {"trials_per_task": 1, "trial_score_sum": "fsum"},
    )
    result = _run(ANALYZE, "-t", str(run_dir), "-o", str(output))
    assert result.returncode == 1
    assert "invalid avg_score for task 'A'" in result.stderr
    assert not output.exists()


def _write_artifacts(tmp_path: Path, row: dict, summary: dict) -> None:
    (tmp_path / "batch_results.json").write_text(json.dumps([row]), encoding="utf-8")
    (tmp_path / "batch_summary.json").write_text(json.dumps(summary), encoding="utf-8")


@pytest.mark.parametrize(
    ("field", "value"),
    [("avg_score", "1.5"), ("avg_score", True), ("pass_at_1", "1"), ("pass_hat_k", True)],
)
def test_integration_check_rejects_malformed_grades_without_fsum_marker(
    tmp_path: Path, integration, field: str, value: object
) -> None:
    row = {
        "task_id": "T001",
        "trials": [{"trial": 1, "passed": True, "task_score": 1.0}],
        "avg_score": 1.0,
        "avg_passed": True,
        "pass_at_1": 1,
        "pass_hat_1": 1,
    }
    row[field] = value
    _write_artifacts(tmp_path, row, {"pass_hat_1": 1, "pass_at_1": 1})
    assert integration._check_batch_artifacts(tmp_path, ["T001"], 1) is False


def test_integration_check_accepts_valid_grades_without_fsum_marker(
    tmp_path: Path, integration
) -> None:
    row = {
        "task_id": "T001",
        "trials": [{"trial": 1, "passed": True, "task_score": 1.0}],
        "avg_score": 1.0,
        "avg_passed": True,
        "pass_at_1": 1,
        "pass_hat_1": 1,
    }
    _write_artifacts(tmp_path, row, {"pass_hat_1": 1, "pass_at_1": 1})
    assert integration._check_batch_artifacts(tmp_path, ["T001"], 1) is True
