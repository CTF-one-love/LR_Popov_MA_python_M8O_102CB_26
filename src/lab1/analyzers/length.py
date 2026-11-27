"""Подсчёт содержательных строк без оценки качества работы."""

from lab1.analysis_models import AnalysisReport, Context, RubricFeedback
from lab1.models import Submission


class LengthAnalyzer:
    """Описывает объём текста и кода, не выставляя балл."""

    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        """Посчитать непустые строки отдельно для двух частей сдачи."""
        text_count = sum(bool(line.strip()) for line in submission.text.splitlines())
        code_count = sum(bool(line.strip()) for line in submission.code.splitlines())
        return AnalysisReport(
            submission_id=submission.submission_id,
            analyzer_id="length",
            analyzer_version="1.0.0",
            rubric_feedback=(
                RubricFeedback("text_lines", f"Непустых строк текста: {text_count}."),
                RubricFeedback("code_lines", f"Непустых строк кода: {code_count}."),
            ),
        )
