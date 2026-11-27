"""Поиск точных совпадений с разрешённым шаблоном задания."""

from lab1.analysis_models import AnalysisReport, Context, Evidence, Similarity
from lab1.models import Submission


class TemplateAnalyzer:
    """Отделяет разрешённое совпадение от подозрений на заимствование."""

    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        """Сопоставить строки кода без обрезки пробелов и с исходной нумерацией."""
        allowed = set(context.assignment.allowed_template_lines)
        evidence: list[Evidence] = []
        total = 0
        for number, line in enumerate(submission.code.splitlines(), start=1):
            if not line.strip():
                continue
            total += 1
            if line in allowed:
                evidence.append(Evidence("code", number, number))
        matched = len(evidence)
        return AnalysisReport(
            submission_id=submission.submission_id,
            analyzer_id="template",
            analyzer_version="1.0.0",
            similarity=Similarity(
                matched,
                total,
                matched / total if total else 0.0,
                "Совпадение с разрешённым шаблоном допустимо; это не вывод о плагиате.",
            ),
            evidence=tuple(evidence),
        )
