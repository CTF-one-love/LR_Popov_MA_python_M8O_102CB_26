"""Модель принятой работы и результаты её регистрации."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class AIDeclaration:
    """Заявление студента об использовании ИИ, а не вывод об авторстве."""

    used: bool
    details: str


@dataclass(frozen=True, slots=True)
class Submission:
    """Одна версия работы, которую после приёма нельзя редактировать.

    Для повторной сдачи изменённой работы нужен новый submission_id.
    Текст и код сохраняются без исправлений для последующего анализа.
    Объект создаётся валидатором из проверенных входных данных.
    """

    submission_id: str
    student_id: str
    assignment_id: str
    timestamp: datetime
    text: str
    code: str
    ai_declaration: AIDeclaration


@dataclass(frozen=True, slots=True)
class StoredSubmission:
    """Принятая версия работы и её устойчивый цифровой отпечаток."""

    submission: Submission
    submission_hash: str


class IntakeStatus(StrEnum):
    """Успешные исходы регистрации работы."""

    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class IntakeResult:
    """Исход приёма и запись, которая фактически хранится в системе."""

    status: IntakeStatus
    record: StoredSubmission
