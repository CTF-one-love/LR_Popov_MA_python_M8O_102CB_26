"""Приём пакета работ отдельно от постановки заданий анализа."""

from dataclasses import dataclass
from pathlib import Path

from lab1.errors import IntakeError
from lab1.intake import SubmissionService
from lab1.models import IntakeStatus, StoredSubmission
from lab1.parser import parse_line
from lab1.repository import InMemorySubmissionRepository
from lab1.sources import JSONLSource
from lab2.models import RecordError


@dataclass(frozen=True, slots=True)
class Batch:
    """Принятые записи остаются доступны даже при отказе постановки."""

    repository: InMemorySubmissionRepository
    records: tuple[StoredSubmission, ...]
    duplicates: int
    errors: tuple[RecordError, ...]


def load_batch(path: Path) -> Batch:
    """Принимать исходные версии существующим сервисом ЛР-1."""
    repository = InMemorySubmissionRepository()
    service = SubmissionService(repository)
    records: list[StoredSubmission] = []
    errors: list[RecordError] = []
    duplicates = 0
    with JSONLSource(path).open() as rows:
        for number, line in enumerate(rows, 1):
            try:
                result = service.accept(parse_line(line))
            except IntakeError as exc:
                errors.append(RecordError(number, exc.code, exc.field, exc.message))
            else:
                if result.status == IntakeStatus.DUPLICATE:
                    duplicates += 1
                else:
                    records.append(result.record)
    return Batch(repository, tuple(records), duplicates, tuple(errors))
