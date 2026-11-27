"""Синхронные анализаторы сдач и их общий контракт."""

from typing import Protocol

from lab1.analysis_models import AnalysisReport, Context
from lab1.models import Submission


class Analyzer(Protocol):
    """Любой анализатор с совместимым методом можно подключить к сервису."""

    def analyze(self, submission: Submission, context: Context) -> AnalysisReport:
        """Вернуть результат, не изменяя исходную работу."""
        ...
