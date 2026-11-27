"""Чтение одной записи JSON без исправления входных данных."""

import json
from typing import Never

from lab1.errors import FormatError


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise FormatError("$", "JSON содержит повторяющиеся имена полей.")
        result[key] = value
    return result


def _reject_constant(_: str) -> Never:
    raise FormatError("$", "JSON содержит недопустимое числовое значение.")


def parse_json(line: str) -> object:
    """Разобрать запись, не скрывая неоднозначные или повреждённые данные.

    Args:
        line: Одна строка входного JSONL.

    Returns:
        Декодированное значение для последующей проверки схемы.

    Raises:
        FormatError: Строку нельзя однозначно интерпретировать как JSON.
    """
    try:
        result: object = json.loads(
            line,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (ValueError, RecursionError) as exc:
        raise FormatError("$", "Некорректный или слишком вложенный JSON.") from exc
    return result
