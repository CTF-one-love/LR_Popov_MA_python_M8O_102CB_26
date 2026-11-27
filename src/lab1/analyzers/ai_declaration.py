"""Дополнительный анализатор для демонстрации расширяемости на защите."""

from lab1.analysis_models import AnalysisReport, Context, RubricFeedback
from lab1.models import Submission


class AIDeclarationAnalyzer:
    """Проверяет полноту декларации, а не происхождение работы."""

    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        """Попросить пояснение, только если студент указал использование ИИ."""
        declaration = submission.ai_declaration
        if declaration.used and not declaration.details.strip():
            message = "Указано использование ИИ, но пояснение отсутствует."
        elif declaration.used:
            message = "Пояснение об использовании ИИ заполнено."
        else:
            message = "Использование ИИ не заявлено; пояснение не требуется."
        return AnalysisReport(
            submission_id=submission.submission_id,
            analyzer_id="ai-declaration",
            analyzer_version="1.0.0",
            rubric_feedback=(RubricFeedback("ai_declaration", message),),
        )
