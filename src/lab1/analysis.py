"""Вызов анализатора по реестру без знания его конкретного класса."""

from collections.abc import Callable

from lab1.analysis_models import AnalysisReport, Context
from lab1.analyzers import Analyzer
from lab1.models import Submission


class AnalysisError(Exception):
    """Безопасное сообщение об ошибке анализа для вызывающего слоя."""

    def __init__(self, code: str, message: str) -> None:
        """Сохранить код и сообщение, не включающее содержимое сдачи."""
        super().__init__(message)
        self.code = code
        self.message = message


class AnalyzerRegistry:
    """Явная регистрация фабрик без глобального изменяемого состояния."""

    def __init__(self) -> None:
        """Создать независимый набор доступных анализаторов."""
        self._factories: dict[str, Callable[[], Analyzer]] = {}

    def register(self, analyzer_id: str, factory: Callable[[], Analyzer]) -> None:
        """Запретить случайное переопределение зарегистрированного анализатора."""
        if not analyzer_id.strip() or analyzer_id in self._factories:
            raise AnalysisError("invalid_registration", "Некорректный ID анализатора.")
        self._factories[analyzer_id] = factory

    def require(self, analyzer_id: str) -> None:
        """Проверить регистрацию до открытия источника данных."""
        if analyzer_id not in self._factories:
            raise AnalysisError("unknown_analyzer", "Анализатор не зарегистрирован.")

    def create(self, analyzer_id: str) -> Analyzer:
        """Создать анализатор по ID, скрыв внутренние ошибки фабрики."""
        self.require(analyzer_id)
        try:
            return self._factories[analyzer_id]()
        except Exception as exc:
            raise AnalysisError(
                "analyzer_error", "Не удалось создать анализатор."
            ) from exc


class AnalysisService:
    """Центральный сервис выполняет любой совместимый анализатор синхронно."""

    def __init__(self, registry: AnalyzerRegistry) -> None:
        """Получить явно собранный реестр фабрик."""
        self._registry = registry

    def analyze(
        self, analyzer_id: str, submission: Submission, context: Context
    ) -> AnalysisReport:
        """Вернуть отчёт или безопасную диагностическую ошибку анализатора."""
        analyzer = self._registry.create(analyzer_id)
        try:
            report = analyzer.analyze(submission, context)
            if (
                report.submission_id != submission.submission_id
                or report.analyzer_id != analyzer_id
                or not report.analyzer_version.strip()
            ):
                raise ValueError("Некорректные метаданные отчёта.")
        except Exception as exc:
            # Содержимое исключения плагина может включать исходный код сдачи.
            raise AnalysisError(
                "analyzer_error", "Не удалось выполнить анализ."
            ) from exc
        return report
