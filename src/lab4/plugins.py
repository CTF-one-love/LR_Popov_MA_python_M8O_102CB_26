"""Явная композиция анализаторов предыдущих лабораторных и fault plugin."""

from typing import Literal, Protocol

from lab1.analysis_models import (
    AnalysisReport,
    Context,
    RubricFeedback,
    SubmissionLookup,
)
from lab1.models import StoredSubmission
from lab2.comparison import ANALYZER_VERSION
from lab3.adapters import prepare_lab1, prepare_similarity
from lab3.cancellation import CancellationToken
from lab3.models import Report, SimilarityReport
from lab4.errors import ErrorCode, PermanentError, TransientError
from lab4.models import PlannedTask


class Plugin(Protocol):
    """Синхронный анализ без внешних эффектов; ошибки классифицируются явно."""

    def run(
        self,
        task: PlannedTask,
        record: StoredSubmission,
        lookup: SubmissionLookup,
        attempt_no: int,
        token: CancellationToken,
    ) -> Report:
        """Вернуть отчёт либо типизированную ошибку, не сохраняя результат."""
        ...


def analyzer_version(analyzer: str) -> str:
    """Версия фиксируется в плане и сверяется при возобновлении."""
    return ANALYZER_VERSION if analyzer in ("token", "ast") else "1.0.0"


class FaultPlugin:
    """Детерминированная зависимость для проверки отказов и тайм-аутов."""

    def run(
        self,
        task: PlannedTask,
        record: StoredSubmission,
        lookup: SubmissionLookup,
        attempt_no: int,
        token: CancellationToken,
    ) -> AnalysisReport:
        """Ошибка зависит от сохранённого номера попытки, а не памяти процесса."""
        token.checkpoint()
        mode = task.spec.mode
        if mode == "permanent":
            raise PermanentError(ErrorCode.INVALID_CODE)
        if mode == "timeout":
            token.wait()
        if attempt_no <= task.spec.fail_attempts:
            if mode == "transient":
                raise TransientError()
            if mode == "unavailable":
                raise TransientError(ErrorCode.DEPENDENCY_UNAVAILABLE)
        return AnalysisReport(record.submission.submission_id, "fault", "1.0.0")


class ExistingPlugin:
    """Использует прежние адаптеры без изменения их контрактов."""

    def run(
        self,
        task: PlannedTask,
        record: StoredSubmission,
        lookup: SubmissionLookup,
        attempt_no: int,
        token: CancellationToken,
    ) -> Report:
        """Выполнить обычный либо парный анализ."""
        spec, assignment = task.spec, task.assignment
        if assignment is None:
            raise PermanentError(ErrorCode.INVALID_CONFIGURATION)
        if spec.analyzer in ("token", "ast"):
            candidate = lookup.get(spec.against or "")
            if candidate is None:
                raise PermanentError(ErrorCode.INVALID_CONFIGURATION)
            method: Literal["token", "ast"] = (
                "token" if spec.analyzer == "token" else "ast"
            )
            prepared = prepare_similarity(record, candidate, assignment, method)
        else:
            prepared = prepare_lab1(record, Context(assignment, lookup), spec.analyzer)
        report = prepared.run(token)
        if isinstance(report, SimilarityReport) and (
            report.pair.left_error or report.pair.right_error
        ):
            raise PermanentError(ErrorCode.INVALID_CODE)
        return report


class WordCountPlugin:
    """Пример нового доверенного plugin: число слов без оценки нарушения."""

    def run(
        self,
        task: PlannedTask,
        record: StoredSubmission,
        lookup: SubmissionLookup,
        attempt_no: int,
        token: CancellationToken,
    ) -> AnalysisReport:
        """Вернуть наблюдаемый показатель без исполнения кода сдачи."""
        token.checkpoint()
        count = len(record.submission.text.split())
        return AnalysisReport(
            record.submission.submission_id,
            "word-count",
            "1.0.0",
            (RubricFeedback("word_count", f"Слов в тексте: {count}."),),
        )


def build_plugins() -> dict[str, Plugin]:
    """Подключить доверенные реализации без импорта из студенческого текста."""
    existing = ExistingPlugin()
    return {
        "length": existing,
        "template": existing,
        "ai-declaration": existing,
        "token": existing,
        "ast": existing,
        "fault": FaultPlugin(),
        "word-count": WordCountPlugin(),
    }
