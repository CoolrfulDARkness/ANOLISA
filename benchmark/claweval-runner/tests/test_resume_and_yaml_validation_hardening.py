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

"""Regression tests for resume checkpoint and task-id validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ce_runner import _common, batch_resume


def _trial(task_id: str = "T001", trial: int = 1, **overrides):
    record = {
        "trial": trial,
        "task_score": 0.5,
        "passed": True,
        "error": None,
        "wall_time_s": 1.0,
        "session_id": f"sid-{task_id}-t{trial}",
        "trace_file": None,
        "session_archive_file": None,
        "session_origin_file": "",
    }
    record.update(overrides)
    return {"task_id": task_id, "trial": record}


def _write_checkpoint(trace_dir: Path, payload) -> Path:
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / batch_resume.CHECKPOINT_FILENAME
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _checkpoint(entries, **overrides):
    payload = {"schema_version": 1, "trials_per_task": 1, "entries": entries}
    payload.update(overrides)
    return payload


def test_atomic_write_json_rejects_non_finite_numbers(tmp_path: Path) -> None:
    target = tmp_path / "batch_results.json"
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            batch_resume.atomic_write_json(target, {"avg_score": bad})
        assert not target.exists()
    batch_resume.atomic_write_json(target, {"avg_score": 0.5})
    assert json.loads(target.read_text(encoding="utf-8")) == {"avg_score": 0.5}


def test_checkpoint_schema_version_must_be_an_integer(tmp_path: Path) -> None:
    trace = tmp_path / "trace"
    _write_checkpoint(trace, _checkpoint([], schema_version=True))
    with pytest.raises(ValueError, match="unsupported schema_version"):
        batch_resume.load_resume_state(trace, ["T001"], 1)


@pytest.mark.parametrize("trace_dir", [123, ["trace"], "", "   ", "bad\x00dir", "bad\ndir"])
def test_checkpoint_trace_dir_must_be_a_usable_path(tmp_path: Path, trace_dir) -> None:
    trace = tmp_path / "trace"
    _write_checkpoint(trace, _checkpoint([], trace_dir=trace_dir))
    with pytest.raises(ValueError, match="invalid trace_dir"):
        batch_resume.load_resume_state(trace, ["T001"], 1)


def test_checkpoint_tool_order_sha256_must_not_be_blank(tmp_path: Path) -> None:
    trace = tmp_path / "trace"
    entry = _trial()
    entry["tool_order_sha256"] = "   "
    _write_checkpoint(trace, _checkpoint([entry]))
    with pytest.raises(ValueError, match="invalid tool_order_sha256"):
        batch_resume.load_resume_state(trace, ["T001"], 1)


@pytest.mark.parametrize("missing", ["passed", "task_score"])
def test_retained_trial_requires_a_complete_grade(tmp_path: Path, missing: str) -> None:
    trace = tmp_path / "trace"
    entry = _trial()
    del entry["trial"][missing]
    _write_checkpoint(trace, _checkpoint([entry]))
    with pytest.raises(ValueError, match="missing passed or task_score"):
        batch_resume.load_resume_state(trace, ["T001"], 1)


def test_retained_error_trial_may_omit_grade_fields(tmp_path: Path) -> None:
    trace = tmp_path / "trace"
    entry = _trial(error="container crashed")
    del entry["trial"]["passed"]
    del entry["trial"]["task_score"]
    _write_checkpoint(trace, _checkpoint([entry]))
    retained, pending = batch_resume.load_resume_state(trace, ["T001"], 1)
    assert [item["task_id"] for item in retained] == ["T001"]
    assert pending == {"T001": []}


@pytest.mark.parametrize(
    "task_id",
    ["CON", "nul", "COM1", "LPT1.txt", "T001.", "T001*", "a?b", "a<b", "a|b", "a\ud800b"],
)
def test_validate_task_id_rejects_names_unsafe_on_windows(task_id: str) -> None:
    with pytest.raises(ValueError, match="path-safe identifier|Invalid task_id"):
        _common.validate_task_id(task_id)


@pytest.mark.parametrize("task_id", ["T001zh_email_triage", "CON1", "task-01_a"])
def test_validate_task_id_keeps_valid_identifiers(task_id: str) -> None:
    assert _common.validate_task_id(task_id) == task_id
