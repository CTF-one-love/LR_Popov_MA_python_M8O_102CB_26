"""Пакетный приём: ошибка одной работы не отменяет остальные."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from lab1.errors import FormatError, IntakeError
from lab1.intake import SubmissionService
from lab1.models import IntakeStatus
from lab1.parser import parse_json


@dataclass(frozen=True, slots=True)
class ImportIssue:
    """Причина отказа и номер исходной строки (с единицы)."""

    line: int
    code: str
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class ImportReport:
    """Итог обработки файла без исходных текстов студенческих работ."""

    accepted: int
    duplicate: int
    errors: tuple[ImportIssue, ...]


def _decode(line: str | bytes) -> str:
    if isinstance(line, str):
        return line
    try:
        return line.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FormatError("$", "Строка не является корректным UTF-8.") from exc


def import_lines(
    lines: Iterable[str | bytes], service: SubmissionService
) -> ImportReport:
    """Принять записи по порядку, не загружая весь исходный файл в память.

    Args:
        lines: Строки JSONL; пустые строки считаются ошибками формата.
        service: Сервис, общий для всех записей данного импорта.

    Returns:
        Счётчики принятых работ, дубликатов и причины отказов.

    Raises:
        OSError: Чтение источника завершилось системной ошибкой.
    """
    accepted = duplicate = 0
    issues: list[ImportIssue] = []
    for number, line in enumerate(lines, start=1):
        try:
            result = service.accept(parse_json(_decode(line)))
        except IntakeError as exc:
            issues.append(ImportIssue(number, exc.code, exc.field, exc.message))
            continue
        if result.status == IntakeStatus.ACCEPTED:
            accepted += 1
        else:
            duplicate += 1
    return ImportReport(accepted, duplicate, tuple(issues))


def import_file(path: Path, service: SubmissionService) -> ImportReport:
    """Открыть JSONL, обработать записи и закрыть файл при любом исходе."""
    # Чтение в байтах позволяет отклонить только строку с плохим UTF-8.
    with path.open("rb") as source:
        return import_lines(source, service)
