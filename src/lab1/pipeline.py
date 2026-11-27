"""Последовательный приём и анализ новых версий из любого источника."""

from dataclasses import dataclass

from lab1.analysis import AnalysisError, AnalysisService
from lab1.analysis_models import AnalysisReport, Context
from lab1.assignments import AssignmentCatalog
from lab1.importer import ImportReport, import_lines
from lab1.intake import SubmissionService
from lab1.models import Submission
from lab1.repository import SubmissionRepository
from lab1.sources import SubmissionSource


@dataclass(frozen=True, slots=True)
class AnalysisIssue:
    """Ошибка отдельного анализатора без отказа в приёме самой сдачи."""

    submission_id: str
    analyzer_id: str | None
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class BatchAnalysisReport:
    """Раздельные итоги регистрации и анализа."""

    intake: ImportReport
    reports: tuple[AnalysisReport, ...]
    analysis_errors: tuple[AnalysisIssue, ...]


def analyze_source(
    source: SubmissionSource,
    repository: SubmissionRepository,
    assignments: AssignmentCatalog,
    service: AnalysisService,
    analyzer_ids: tuple[str, ...],
) -> BatchAnalysisReport:
    """Анализировать новые записи, не прерывая импорт при сбое анализатора."""
    reports: list[AnalysisReport] = []
    errors: list[AnalysisIssue] = []

    def analyze_accepted(submission: Submission) -> None:
        assignment = assignments.get(submission.assignment_id)
        if assignment is None:
            errors.append(
                AnalysisIssue(
                    submission.submission_id,
                    None,
                    "unknown_assignment",
                    "Требования задания не найдены.",
                )
            )
            return
        context = Context(assignment, repository)
        for analyzer_id in analyzer_ids:
            try:
                reports.append(service.analyze(analyzer_id, submission, context))
            except AnalysisError as exc:
                errors.append(
                    AnalysisIssue(
                        submission.submission_id, analyzer_id, exc.code, exc.message
                    )
                )

    # Источник принадлежит вызывающему коду; ни один анализатор не открывает файл.
    with source.open() as lines:
        intake = import_lines(lines, SubmissionService(repository), analyze_accepted)
    return BatchAnalysisReport(intake, tuple(reports), tuple(errors))
