import json
from pathlib import Path
from typing import Any

import pytest

from lab1.analysis import AnalysisService
from lab1.analysis_models import AnalysisReport, Assignment, Context
from lab1.assignments import InMemoryAssignmentCatalog, load_assignments
from lab1.cli import main
from lab1.composition import build_registry
from lab1.errors import SchemaError
from lab1.models import Submission
from lab1.pipeline import analyze_source
from lab1.repository import InMemorySubmissionRepository
from lab1.sources import InMemorySource, JSONLSource, SubmissionSource

_DATA = Path(__file__).resolve().parents[1] / "data"


class BrokenAnalyzer:
    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        raise RuntimeError("test failure")


@pytest.mark.parametrize("kind", ["jsonl", "memory"])
def test_pipeline_contract(kind: str, raw: dict[str, Any], tmp_path: Path) -> None:
    records = [
        json.dumps(raw),
        "{",
        json.dumps(raw),
        json.dumps({**raw, "text": "conflict"}),
        json.dumps({**raw, "submission_id": "second"}),
        json.dumps({**raw, "submission_id": "third", "assignment_id": "missing"}),
        json.dumps({**raw, "student_id": 7}),
    ]
    lines = tuple((record + "\n").encode() for record in records)
    source: SubmissionSource
    if kind == "jsonl":
        path = tmp_path / "input.jsonl"
        path.write_bytes(b"".join(lines))
        source = JSONLSource(path)
    else:
        source = InMemorySource(lines)
    registry = build_registry()
    registry.register("broken", BrokenAnalyzer)
    repository = InMemorySubmissionRepository()
    report = analyze_source(
        source,
        repository,
        load_assignments(_DATA / "assignments.json"),
        AnalysisService(registry),
        ("length", "broken", "template"),
    )
    assert (report.intake.accepted, report.intake.duplicate) == (3, 1)
    assert [e.code for e in report.intake.errors] == [
        "format_error",
        "conflict",
        "schema_error",
    ]
    assert [r.analyzer_id for r in report.reports] == [
        "length",
        "template",
        "length",
        "template",
    ]
    assert [e.code for e in report.analysis_errors] == [
        "analyzer_error",
        "analyzer_error",
        "unknown_assignment",
    ]
    assert len(repository) == 3
    stored = repository.get(raw["submission_id"])
    assert stored is not None
    assert stored.submission.text == raw["text"]


@pytest.mark.parametrize(
    "content",
    [
        "{}",
        "[{}]",
        '[{"assignment_id":" ","title":"A","allowed_template_lines":[]}]',
        '[{"assignment_id":"x","title":0,"allowed_template_lines":[]}]',
        '[{"assignment_id":"x","title":"A","allowed_template_lines":false}]',
        '[{"assignment_id":"x","title":"A","allowed_template_lines":[" "]}]',
        '[{"assignment_id":"x","title":"A","allowed_template_lines":["a\\nb"]}]',
        '[{"assignment_id":"x","title":"A","allowed_template_lines":[1]}]',
    ],
)
def test_invalid_catalog(content: str, tmp_path: Path) -> None:
    path = tmp_path / "assignments.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SchemaError):
        load_assignments(path)


def test_duplicate_assignment() -> None:
    assignment = Assignment("x", "A", ())
    with pytest.raises(SchemaError):
        InMemoryAssignmentCatalog((assignment, assignment))


def test_cli_analyze(capsys: pytest.CaptureFixture[str]) -> None:
    args = [
        "analyze",
        str(_DATA / "submissions.jsonl"),
        "--assignments",
        str(_DATA / "assignments.json"),
    ]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["intake"] == {"accepted": 2, "duplicate": 1, "errors": []}
    assert len(result["reports"]) == 4
    assert result["reports"][0]["rubric_feedback"][0]["score"] is None
    assert result["reports"][1]["evidence"][0]["start_line"] == 1
    assert main([*args, "--analyzer", "ai-declaration"]) == 0
    assert len(json.loads(capsys.readouterr().out)["reports"]) == 2
    assert main([*args, "--analyzer", "unknown"]) == 2
    assert not capsys.readouterr().out
    assert main([*args[:2], "--assignments", "missing.json"]) == 2
    assert not capsys.readouterr().out
    assert main(["analyze", str(_DATA / "invalid_submissions.jsonl"), *args[2:]]) == 1
    assert json.loads(capsys.readouterr().out)["intake"]["errors"]
