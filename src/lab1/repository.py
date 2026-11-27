"""Хранение зарегистрированных версий независимо от способа доступа."""

from typing import Protocol

from lab1.errors import SubmissionConflictError
from lab1.models import StoredSubmission


class SubmissionRepository(Protocol):
    """Контракт хранения: ранее принятую версию нельзя перезаписывать.

    На этапе А операции выполняются последовательно в одном процессе.
    """

    def get(self, submission_id: str) -> StoredSubmission | None:
        """Найти принятую сдачу либо вернуть None."""
        ...

    def add(self, record: StoredSubmission) -> None:
        """Сохранить новую запись; занятый ID вызывает конфликт."""
        ...


class InMemorySubmissionRepository:
    """Хранилище на время одного запуска программы."""

    def __init__(self) -> None:
        """Создать независимое пустое хранилище."""
        self._records: dict[str, StoredSubmission] = {}

    def get(self, submission_id: str) -> StoredSubmission | None:
        """Найти принятую сдачу по её идентификатору."""
        return self._records.get(submission_id)

    def add(self, record: StoredSubmission) -> None:
        """Добавить сдачу, не заменяя запись под тем же ID."""
        key = record.submission.submission_id
        if key in self._records:
            raise SubmissionConflictError()
        self._records[key] = record

    def __len__(self) -> int:
        """Вернуть число зарегистрированных версий."""
        return len(self._records)
