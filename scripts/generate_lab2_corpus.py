"""Воспроизводимый учебный корпус без реальных студенческих работ."""

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / "data/lab2"
_TEMPLATE = 'print("ready")'
# Независимо придуманные способы решения двух простых задач.
# Первые три семейства каждого задания используются для настройки.
_BASES = {
    "lab2-sum": (
        "def solve(values):\n    total = 0\n    for value in values:\n"
        "        total += value\n    return total",
        "def solve(values):\n    return sum(values)",
        "def solve(values):\n    total = 0\n    index = 0\n"
        "    while index < len(values):\n        total += values[index]\n"
        "        index += 1\n    return total",
        "def solve(values):\n    result = 0\n    for index in range(len(values)):\n"
        "        result += values[index]\n    return result",
        "def solve(values):\n    if not values:\n        return 0\n"
        "    return values[0] + solve(values[1:])",
        "def solve(values):\n    from functools import reduce\n"
        "    return reduce(lambda a, b: a + b, values, 0)",
    ),
    "lab2-count": (
        "def solve(values):\n    count = 0\n    for value in values:\n"
        "        if value > 0:\n            count += 1\n    return count",
        "def solve(values):\n    return sum(1 for value in values if value > 0)",
        "def solve(values):\n    return len([value for value in values if value > 0])",
        "def solve(values):\n    total = 0\n    for item in values:\n"
        "        total += item > 0\n    return total",
        "def solve(values):\n    return len(list(filter(lambda x: x > 0, values)))",
        "def solve(values):\n    count = 0\n    index = 0\n"
        "    while index < len(values):\n        count += int(values[index] > 0)\n"
        "        index += 1\n    return count",
    ),
}
_RENAMES = {
    "values": "numbers",
    "total": "acc",
    "value": "element",
    "index": "pos",
    "result": "acc",
    "item": "element",
    "count": "acc",
    "x": "element",
    "a": "first",
    "b": "second",
}


def _rename(code: str) -> str:
    # Только контролируемые примеры без строковых литералов и комментариев.
    # Это генерация корпуса, а не алгоритм нормализации произвольного кода.
    return re.sub(r"\b[A-Za-z_]\w*\b", lambda m: _RENAMES.get(m[0], m[0]), code)


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def main() -> None:
    """Сгенерировать корпус и разбиение по семействам без случайного выбора."""
    _ROOT.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    origins: list[dict[str, object]] = []
    labels: list[dict[str, object]] = []
    splits: dict[str, list[str]] = {"tuning": [], "evaluation": []}

    def add(
        sid: str,
        assignment: str,
        family: str,
        variant: str,
        code: str,
        parent: str | None,
        student: str | None = None,
    ) -> None:
        records.append(
            {
                "submission_id": sid,
                "student_id": student or f"student-{sid}",
                "assignment_id": assignment,
                "timestamp": "2026-01-01T09:00:00Z",
                "text": "Синтетический учебный пример.",
                "code": code,
                "ai_declaration": {"used": False, "details": ""},
            }
        )
        origins.append(
            {
                "submission_id": sid,
                "assignment_id": assignment,
                "family_id": family,
                "variant": variant,
                "source_submission_id": parent,
                "origin": "synthetic_reference"
                if parent is None
                else "derived_reference",
            }
        )

    def pair(left: str, right: str, split: str, derived: bool, template: bool) -> None:
        labels.append(
            {
                "left_id": left,
                "right_id": right,
                "split": split,
                "derivation_relation": derived,
                "template_only": template,
            }
        )

    for assignment, bases in _BASES.items():
        for index, code in enumerate(bases):
            family = f"{assignment}-f{index + 1}"
            split = "tuning" if index < 3 else "evaluation"
            splits[split].append(family)
            base, copy, changed = (
                f"{family}-{suffix}" for suffix in ("base", "copy", "edit")
            )
            # Шаблон идентичен во всех вариантах; изменяется только решение.
            prefix = f"{_TEMPLATE}\n" if index % 3 != 2 else ""
            full_code = f"{prefix}{code}\n"
            add(base, assignment, family, "original", full_code, None)
            add(copy, assignment, family, "exact_copy", full_code, base)
            variant = "formatting" if index % 2 == 0 else "rename"
            modified = (
                "# учебное форматирование\n" + "\n\n".join(code.splitlines()) + "\n"
                if variant == "formatting"
                else _rename(code + "\n")
            )
            add(changed, assignment, family, variant, f"{prefix}{modified}", base)
            pair(base, copy, split, True, False)
            pair(base, changed, split, True, False)
            pair(copy, changed, split, True, False)
        for start, split in ((1, "tuning"), (4, "evaluation")):
            families = [f"{assignment}-f{number}" for number in range(start, start + 3)]
            for i, left in enumerate(families):
                for right in families[i + 1 :]:
                    shared_template = right != families[-1]
                    pair(f"{left}-base", f"{right}-base", split, False, shared_template)
                    pair(f"{left}-edit", f"{right}-copy", split, False, shared_template)
    # Независимые пустые решения с одним шаблоном проверяют отказ от score.
    for split in splits:
        ids = []
        for number in (1, 2):
            family = f"lab2-sum-template-{split}-{number}"
            sid = f"{family}-base"
            splits[split].append(family)
            add(sid, "lab2-sum", family, "template_only", _TEMPLATE + "\n", None)
            ids.append(sid)
        pair(ids[0], ids[1], split, False, True)
    family = "lab2-sum-f1"
    add(
        f"{family}-revision",
        "lab2-sum",
        family,
        "student_revision",
        f"{_TEMPLATE}\n{_BASES['lab2-sum'][0]}\n# новая версия\n",
        f"{family}-base",
        f"student-{family}-base",
    )
    _write_jsonl(_ROOT / "corpus.jsonl", records)
    _write_jsonl(_ROOT / "provenance.jsonl", origins)
    _write_jsonl(_ROOT / "pairs.jsonl", labels)
    (_ROOT / "split.json").write_text(
        json.dumps(splits, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    assignments = [
        {"assignment_id": key, "title": title, "allowed_template_lines": [_TEMPLATE]}
        for key, title in (
            ("lab2-sum", "Сумма элементов"),
            ("lab2-count", "Количество положительных"),
        )
    ]
    (_ROOT / "assignments.json").write_text(
        json.dumps(assignments, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"Сдач: {len(records)}; пар: {len(labels)}; "
        f"семейств: {sum(map(len, splits.values()))}"
    )


if __name__ == "__main__":
    main()
