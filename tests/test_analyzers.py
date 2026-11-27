from dataclasses import FrozenInstanceError, replace
from typing import Any

import pytest

from lab1.analysis import AnalysisError, AnalysisService, AnalyzerRegistry
from lab1.analysis_models import AnalysisReport, Assignment, Context
from lab1.analyzers import Analyzer
from lab1.analyzers.ai_declaration import AIDeclarationAnalyzer
from lab1.analyzers.length import LengthAnalyzer
from lab1.analyzers.template import TemplateAnalyzer
from lab1.composition import build_registry
from lab1.models import AIDeclaration, Submission
from lab1.repository import InMemorySubmissionRepository
from lab1.validation import validate_submission


@pytest.fixture
def context() -> Context:
    return Context(
        Assignment("lab-1", "Задание", ("print('demo')", "  indented")),
        InMemorySubmissionRepository(),
    )


@pytest.fixture(params=["length", "template", "ai-declaration"])
def analyzer(request: pytest.FixtureRequest) -> tuple[str, Analyzer]:
    analyzer_id = str(request.param)
    return analyzer_id, build_registry().create(analyzer_id)


@pytest.mark.parametrize("empty", [False, True])
def test_shared_analyzer_contract(
    analyzer: tuple[str, Analyzer],
    raw: dict[str, Any],
    context: Context,
    empty: bool,
) -> None:
    if empty:
        raw.update(text="\n \t", code="")
    else:
        raw.update(text="\n first\n\nsecond\n", code="\nprint('demo')\n  indented\n")
    submission = validate_submission(raw)
    snapshot = replace(submission, ai_declaration=replace(submission.ai_declaration))
    analyzer_id, instance = analyzer
    report = instance.analyze(submission, context)
    assert isinstance(report, AnalysisReport)
    assert report.analyzer_id == analyzer_id
    assert report.submission_id == submission.submission_id
    assert report.analyzer_version
    assert report == instance.analyze(submission, context)
    assert submission == snapshot
    for evidence in report.evidence:
        assert evidence.field in {"text", "code"}
        content = submission.text if evidence.field == "text" else submission.code
        line_count = len(content.splitlines())
        assert 1 <= evidence.start_line <= evidence.end_line <= line_count
    assert all(item.score is None for item in report.rubric_feedback)
    with pytest.raises(FrozenInstanceError):
        report.analyzer_id = "changed"  # type: ignore[misc]


def test_length_counts_nonempty_lines(raw: dict[str, Any], context: Context) -> None:
    raw.update(text="one\n \n two\r\n\t", code="\n x\n\ty\n\n z\n")
    report = LengthAnalyzer().analyze(validate_submission(raw), context)
    assert [f.message for f in report.rubric_feedback] == [
        "Непустых строк текста: 2.",
        "Непустых строк кода: 3.",
    ]
    assert all(f.score is None for f in report.rubric_feedback)
    assert report.similarity is None


def test_template_exact_matching_and_original_lines(
    raw: dict[str, Any], context: Context
) -> None:
    raw["code"] = "\nprint('demo')\r\n print('demo')\n\t\n  indented\nprint('demo')"
    report = TemplateAnalyzer().analyze(validate_submission(raw), context)
    assert report.similarity is not None
    assert report.similarity.matched_lines == 3
    assert report.similarity.total_lines == 4
    assert report.similarity.ratio == 0.75
    assert "допустимо" in report.similarity.explanation
    assert [(e.field, e.start_line, e.end_line) for e in report.evidence] == [
        ("code", 2, 2),
        ("code", 5, 5),
        ("code", 6, 6),
    ]


@pytest.mark.parametrize("code", ["", " \n\t", "different"])
def test_template_no_match(raw: dict[str, Any], context: Context, code: str) -> None:
    raw["code"] = code
    report = TemplateAnalyzer().analyze(validate_submission(raw), context)
    assert report.similarity is not None
    assert report.similarity.ratio == 0.0
    assert report.evidence == ()


@pytest.mark.parametrize(
    ("used", "details", "expected"),
    [
        (True, " \t", "отсутствует"),
        (True, "Описание", "заполнено"),
        (False, "", "не требуется"),
    ],
)
def test_ai_declaration(
    raw: dict[str, Any], context: Context, used: bool, details: str, expected: str
) -> None:
    submission = replace(
        validate_submission(raw), ai_declaration=AIDeclaration(used, details)
    )
    report = AIDeclarationAnalyzer().analyze(submission, context)
    assert expected in report.rubric_feedback[0].message
    assert report.rubric_feedback[0].score is None


class CustomAnalyzer:
    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        return AnalysisReport(submission.submission_id, "custom", "2.0")


class BrokenAnalyzer:
    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        raise RuntimeError("private content")


class WrongReportAnalyzer:
    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        return AnalysisReport("wrong", "wrong", "")


def test_register_without_service_changes(
    raw: dict[str, Any], context: Context
) -> None:
    registry = AnalyzerRegistry()
    service = AnalysisService(registry)
    registry.register("custom", CustomAnalyzer)
    result = service.analyze("custom", validate_submission(raw), context)
    assert result.analyzer_version == "2.0"
    for analyzer_id in ("custom", " "):
        with pytest.raises(AnalysisError) as caught:
            registry.register(analyzer_id, CustomAnalyzer)
        assert caught.value.code == "invalid_registration"
    with pytest.raises(AnalysisError) as caught:
        service.analyze("unknown", validate_submission(raw), context)
    assert caught.value.code == "unknown_analyzer"


@pytest.mark.parametrize("factory", [BrokenAnalyzer, WrongReportAnalyzer])
def test_analyzer_failure_is_safe(
    factory: type[Analyzer], raw: dict[str, Any], context: Context
) -> None:
    registry = AnalyzerRegistry()
    registry.register("broken", factory)
    with pytest.raises(AnalysisError) as caught:
        AnalysisService(registry).analyze("broken", validate_submission(raw), context)
    assert caught.value.code == "analyzer_error"
    assert "private content" not in caught.value.message


def test_factory_failure_is_safe(raw: dict[str, Any], context: Context) -> None:
    def broken_factory() -> Analyzer:
        raise RuntimeError("private content")

    registry = AnalyzerRegistry()
    registry.register("broken", broken_factory)
    with pytest.raises(AnalysisError) as caught:
        AnalysisService(registry).analyze("broken", validate_submission(raw), context)
    assert caught.value.code == "analyzer_error"
    assert "private content" not in caught.value.message
