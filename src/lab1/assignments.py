"""Каталог требований заданий, независимый от сервиса анализа."""

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from lab1.analysis_models import Assignment
from lab1.errors import SchemaError
from lab1.parser import parse_json


class AssignmentCatalog(Protocol):
    """Доступ к требованиям по идентификатору задания."""

    def get(self, assignment_id: str) -> Assignment | None:
        """Вернуть требования либо None для неизвестного задания."""
        ...


class InMemoryAssignmentCatalog:
    """Небольшой каталог требований, загружаемый один раз на запуск."""

    def __init__(self, assignments: Iterable[Assignment]) -> None:
        """Не разрешать неоднозначный выбор требований по одному ID."""
        self._items: dict[str, Assignment] = {}
        for assignment in assignments:
            if assignment.assignment_id in self._items:
                raise SchemaError("assignment_id", "Повторяющийся ID задания.")
            self._items[assignment.assignment_id] = assignment

    def get(self, assignment_id: str) -> Assignment | None:
        """Найти требования задания."""
        return self._items.get(assignment_id)


def _parse_assignment(raw: object) -> Assignment:
    if not isinstance(raw, dict) or set(raw) != {
        "assignment_id",
        "title",
        "allowed_template_lines",
    }:
        raise SchemaError("assignment", "Некорректные поля задания.")
    assignment_id = raw["assignment_id"]
    title = raw["title"]
    lines = raw["allowed_template_lines"]
    if not isinstance(assignment_id, str) or not assignment_id.strip():
        raise SchemaError("assignment_id", "Требуется непустая строка.")
    if not isinstance(title, str) or not title.strip():
        raise SchemaError("title", "Требуется непустая строка.")
    if not isinstance(lines, list):
        raise SchemaError("allowed_template_lines", "Требуется список строк.")
    templates: list[str] = []
    for line in lines:
        if not isinstance(line, str) or not line.strip() or line.splitlines() != [line]:
            raise SchemaError("allowed_template_lines", "Требуется непустая строка.")
        templates.append(line)
    return Assignment(assignment_id, title, tuple(templates))


def load_assignments(path: Path) -> InMemoryAssignmentCatalog:
    """Загрузить локальный каталог по согласованной схеме учебного примера."""
    raw = parse_json(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise SchemaError("assignments", "Требуется список заданий.")
    return InMemoryAssignmentCatalog(_parse_assignment(item) for item in raw)
