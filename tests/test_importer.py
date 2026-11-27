import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from lab1.importer import import_file, import_lines
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository


def test_mixed_import_continues_after_errors(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    lines = [
        json.dumps(raw),
        "{",
        b"\xff\n",
        json.dumps({**raw, "student_id": ""}),
        json.dumps({**raw, "text": "conflict"}),
        json.dumps(raw),
        "",
        json.dumps({**raw, "submission_id": "demo-002"}),
    ]
    report = import_lines(iter(lines), SubmissionService(repository))
    assert (report.accepted, report.duplicate, len(report.errors)) == (2, 1, 5)
    assert [(issue.line, issue.code) for issue in report.errors] == [
        (2, "format_error"),
        (3, "format_error"),
        (4, "schema_error"),
        (5, "conflict"),
        (7, "format_error"),
    ]
    assert len(repository) == 2
    stored = repository.get(raw["submission_id"])
    assert stored is not None
    assert stored.submission.text == raw["text"]


def test_file_is_closed_after_success(raw: dict[str, Any]) -> None:
    source = io.BytesIO(json.dumps(raw).encode("utf-8"))
    with patch.object(Path, "open", return_value=source):
        report = import_file(Path("synthetic.jsonl"), _service())
    assert report.accepted == 1
    assert source.closed


def test_file_is_closed_after_unexpected_failure() -> None:
    source = io.BytesIO(b"{}\n")
    service = _service()
    with (
        patch.object(Path, "open", return_value=source),
        patch.object(service, "accept", side_effect=RuntimeError("test failure")),
        pytest.raises(RuntimeError),
    ):
        import_file(Path("synthetic.jsonl"), service)
    assert source.closed


def test_file_is_closed_after_rejected_record() -> None:
    source = io.BytesIO(b"{\n")
    with patch.object(Path, "open", return_value=source):
        report = import_file(Path("synthetic.jsonl"), _service())
    assert report.errors[0].code == "format_error"
    assert source.closed


def test_imported_code_is_never_executed(raw: dict[str, Any], tmp_path: Path) -> None:
    marker = tmp_path / "must-not-exist.txt"
    raw["code"] = f"open({str(marker)!r}, 'w').write('executed')"
    report = import_lines([json.dumps(raw)], _service())
    assert report.accepted == 1
    assert not marker.exists()


def _service() -> SubmissionService:
    return SubmissionService(InMemorySubmissionRepository())
