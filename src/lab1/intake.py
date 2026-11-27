"""Регистрация сдач и защита от повторной записи одной версии."""

from lab1.errors import SubmissionConflictError
from lab1.hashing import submission_hash
from lab1.models import IntakeResult, IntakeStatus, StoredSubmission
from lab1.repository import SubmissionRepository
from lab1.validation import validate_submission


class SubmissionService:
    """Сервис приёма работ, не зависящий от CLI или файловой системы."""

    def __init__(self, repository: SubmissionRepository) -> None:
        """Получить хранилище, в котором регистрируются сдачи."""
        self._repository = repository

    def accept(self, raw: object) -> IntakeResult:
        """Зарегистрировать одну версию работы.

        Args:
            raw: Непроверенные данные студенческой сдачи.

        Returns:
            Новая или ранее принятая запись без создания дубликата.

        Raises:
            SchemaError: Входные данные не соответствуют контракту.
            SubmissionConflictError: ID уже занят другим содержимым.
        """
        submission = validate_submission(raw)
        digest = submission_hash(submission)
        existing = self._repository.get(submission.submission_id)
        if existing is not None:
            if existing.submission_hash != digest:
                raise SubmissionConflictError()
            return IntakeResult(IntakeStatus.DUPLICATE, existing)
        record = StoredSubmission(submission, digest)
        self._repository.add(record)
        return IntakeResult(IntakeStatus.ACCEPTED, record)
