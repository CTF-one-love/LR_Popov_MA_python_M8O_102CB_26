"""Проверка входного контракта независимо от способа доставки работы."""

import re
from datetime import UTC, datetime
from typing import cast

from lab1.errors import SchemaError
from lab1.models import AIDeclaration, Submission

_SUBMISSION_FIELDS = (
    "submission_id",
    "student_id",
    "assignment_id",
    "timestamp",
    "text",
    "code",
    "ai_declaration",
)
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _object(value: object, required: tuple[str, ...], field: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise SchemaError(field, "Ожидается JSON-объект.")
    if any(not isinstance(key, str) for key in value):
        raise SchemaError(field, "Имена полей должны быть строками.")
    data = cast(dict[str, object], value)
    for key in required:
        if key not in data:
            path = key if field == "$" else f"{field}.{key}"
            raise SchemaError(path, "Обязательное поле отсутствует.")
    if data.keys() - set(required):
        # Имя произвольного ключа тоже может содержать закрытые данные.
        raise SchemaError(field, "Объект содержит неизвестное поле.")
    return data


def _string(value: object, field: str, *, nonempty: bool = False) -> str:
    if not isinstance(value, str):
        raise SchemaError(field, "Ожидается строка.")
    if nonempty and not value.strip():
        raise SchemaError(field, "Поле не может быть пустым.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SchemaError(field, "Некорректный символ Unicode.") from exc
    return value


def _timestamp(value: object) -> datetime:
    raw = _string(value, "timestamp")
    if not _TIMESTAMP.fullmatch(raw):
        raise SchemaError("timestamp", "Нужны дата, время и часовой пояс ISO 8601.")
    try:
        return datetime.fromisoformat(raw).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise SchemaError("timestamp", "Некорректная дата или время.") from exc


def _declaration(value: object) -> AIDeclaration:
    data = _object(value, ("used", "details"), "ai_declaration")
    used = data["used"]
    if not isinstance(used, bool):
        raise SchemaError("ai_declaration.used", "Ожидается true или false.")
    details = _string(data["details"], "ai_declaration.details")
    # Неполное пояснение не лишает студента возможности сдать работу.
    # Содержательную проверку декларации выполнит отдельный анализатор.
    return AIDeclaration(used, details)


def validate_submission(raw: object) -> Submission:
    """Проверить структуру и создать независимый снимок входной сдачи.

    Args:
        raw: Данные из JSON или прямого вызова сервиса.

    Returns:
        Проверенная работа; время приведено к UTC, текст и код сохранены.

    Raises:
        SchemaError: Поля не соответствуют контракту.
    """
    data = _object(raw, _SUBMISSION_FIELDS, "$")
    return Submission(
        submission_id=_string(data["submission_id"], "submission_id", nonempty=True),
        student_id=_string(data["student_id"], "student_id", nonempty=True),
        assignment_id=_string(data["assignment_id"], "assignment_id", nonempty=True),
        timestamp=_timestamp(data["timestamp"]),
        text=_string(data["text"], "text"),
        code=_string(data["code"], "code"),
        ai_declaration=_declaration(data["ai_declaration"]),
    )
