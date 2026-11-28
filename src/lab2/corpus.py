"""Проверка происхождения и независимости учебных наборов."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from lab1.parser import parse_json, parse_line
from lab2.comparison import FeatureIndex, eligible


@dataclass(frozen=True, slots=True)
class LabeledPair:
    """Происхождение пары, не оценка поведения студента."""

    left_id: str
    right_id: str
    split: str
    derivation_relation: bool
    template_only: bool


def _objects(path: Path) -> Iterator[dict[str, object]]:
    with path.open("rb") as stream:
        for row in stream:
            raw = parse_line(row)
            if not isinstance(raw, dict) or not all(isinstance(k, str) for k in raw):
                raise ValueError("Ожидается объект метаданных.")
            yield raw


def _string(row: dict[str, object], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Некорректное поле {key}.")
    return value


def _boolean(row: dict[str, object], key: str) -> bool:
    value = row.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"Некорректное поле {key}.")
    return value


def load_labels(directory: Path, index: FeatureIndex) -> tuple[LabeledPair, ...]:
    """Проверить все метаданные и вернуть фиксированные пары эксперимента."""
    split = parse_json((directory / "split.json").read_text(encoding="utf-8"))
    if not isinstance(split, dict) or set(split) != {"tuning", "evaluation"}:
        raise ValueError("Ожидаются два набора семейств.")
    family_split: dict[str, str] = {}
    for name in ("tuning", "evaluation"):
        families = split[name]
        if not isinstance(families, list) or not families:
            raise ValueError("Набор семейств пуст или некорректен.")
        for family in families:
            if (
                not isinstance(family, str)
                or not family.strip()
                or family in family_split
            ):
                raise ValueError("Повтор семейства или утечка между наборами.")
            family_split[family] = name
    origins: dict[str, tuple[str, str, str | None]] = {}
    for row in _objects(directory / "provenance.jsonl"):
        sid = _string(row, "submission_id")
        family = _string(row, "family_id")
        assignment = _string(row, "assignment_id")
        variant = _string(row, "variant")
        origin = _string(row, "origin")
        parent = row.get("source_submission_id")
        if parent is not None and not isinstance(parent, str):
            raise ValueError("Некорректный источник варианта.")
        if sid in origins or family not in family_split:
            raise ValueError("Повтор ID или неизвестное семейство.")
        if index.get(sid).assignment_id != assignment:
            raise ValueError("Задание метаданных не соответствует сдаче.")
        if parent is None:
            if (
                variant not in {"original", "template_only"}
                or origin != "synthetic_reference"
            ):
                raise ValueError("Некорректное происхождение исходного решения.")
        elif origin != "derived_reference" or variant not in {
            "exact_copy",
            "formatting",
            "rename",
            "student_revision",
        }:
            raise ValueError("Некорректное происхождение производного решения.")
        origins[sid] = (family, assignment, parent)
    if len(origins) != len(index) or set(family_split) != {
        v[0] for v in origins.values()
    }:
        raise ValueError("Метаданные не покрывают корпус или разбиение.")
    for sid, (family, assignment, parent) in origins.items():
        seen = {sid}
        while parent is not None:
            if parent in seen or parent not in origins:
                raise ValueError("Цикл или отсутствующий источник варианта.")
            seen.add(parent)
            next_family, next_assignment, parent = origins[parent]
            if (next_family, next_assignment) != (family, assignment):
                raise ValueError("Производная работа покинула исходное семейство.")
    labels: list[LabeledPair] = []
    pairs: set[frozenset[str]] = set()
    for row in _objects(directory / "pairs.jsonl"):
        left, right = _string(row, "left_id"), _string(row, "right_id")
        name = _string(row, "split")
        derived = _boolean(row, "derivation_relation")
        template = _boolean(row, "template_only")
        a, b = index.get(left), index.get(right)
        fa, fb = origins[left][0], origins[right][0]
        key = frozenset((left, right))
        if key in pairs or not eligible(a, b):
            raise ValueError("Повтор или недопустимая размеченная пара.")
        if family_split[fa] != name or family_split[fb] != name:
            raise ValueError("Пара пересекает наборы настройки и оценки.")
        if derived != (fa == fb) or (template and derived):
            raise ValueError("Противоречивая разметка происхождения.")
        if template and not (a.template.matched_lines and b.template.matched_lines):
            raise ValueError("Шаблонная пара не содержит шаблон в обеих сдачах.")
        pairs.add(key)
        labels.append(LabeledPair(left, right, name, derived, template))
    if len(index) < 30 or len(labels) < 40 or sum(p.template_only for p in labels) < 5:
        raise ValueError("Недостаточный объём учебного корпуса.")
    for name in ("tuning", "evaluation"):
        if {p.derivation_relation for p in labels if p.split == name} != {True, False}:
            raise ValueError("В каждом наборе нужны оба класса пар.")
    return tuple(labels)
