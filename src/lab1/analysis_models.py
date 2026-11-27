"""Данные задания и результаты анализа, не изменяющие принятую сдачу."""

from dataclasses import dataclass
from typing import Protocol

from lab1.models import StoredSubmission


@dataclass(frozen=True, slots=True)
class Assignment:
    """Требования задания и разрешённые строки шаблона кода."""

    assignment_id: str
    title: str
    allowed_template_lines: tuple[str, ...]


class SubmissionLookup(Protocol):
    """Анализатору доступно чтение, но не изменение реестра сдач."""

    def get(self, submission_id: str) -> StoredSubmission | None:
        """Найти зарегистрированную версию работы."""
        ...


@dataclass(frozen=True, slots=True)
class Context:
    """Требования текущего задания и доступ к зарегистрированным версиям."""

    assignment: Assignment
    submissions: SubmissionLookup


@dataclass(frozen=True, slots=True)
class RubricFeedback:
    """Пояснение по критерию без обязательного выставления балла."""

    criterion: str
    message: str
    score: float | None = None


@dataclass(frozen=True, slots=True)
class Evidence:
    """Диапазон исходных строк включительно, с нумерацией от единицы."""

    field: str
    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class Similarity:
    """Доля непустых строк кода, совпавших с разрешённым шаблоном."""

    matched_lines: int
    total_lines: int
    ratio: float
    explanation: str


@dataclass(frozen=True, slots=True)
class AnalysisReport:
    """Результат одного анализатора для конкретной версии сдачи."""

    submission_id: str
    analyzer_id: str
    analyzer_version: str
    rubric_feedback: tuple[RubricFeedback, ...] = ()
    similarity: Similarity | None = None
    evidence: tuple[Evidence, ...] = ()
