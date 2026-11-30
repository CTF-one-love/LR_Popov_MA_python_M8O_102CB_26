"""Подготовка воспроизводимого плана из JSON-конфигурации и JSONL."""

from pathlib import Path
from typing import Any, cast

from lab1.assignments import load_assignments
from lab1.errors import IntakeError
from lab1.intake import SubmissionService
from lab1.models import StoredSubmission
from lab1.parser import parse_json, parse_line
from lab1.repository import InMemorySubmissionRepository
from lab4.models import JobSpec, Plan, PlannedTask
from lab4.plugins import analyzer_version
from lab4.retry import RetryPolicy


def load_plan(config: Path, source: Path, assignments: Path) -> Plan:
    """Проверить настройки и сохранить только валидные версии сдач."""
    raw = parse_json(config.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != {"run_id", "policy", "jobs"}:
        raise ValueError("Некорректная структура конфигурации.")
    data = cast(dict[str, Any], raw)
    run_id = data["run_id"]
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("Требуется run_id.")
    if not isinstance(data["policy"], dict) or not isinstance(data["jobs"], list):
        raise ValueError("Некорректные policy или jobs.")
    policy = RetryPolicy(**data["policy"])
    specs = tuple(JobSpec(**item) for item in data["jobs"])
    if not specs or len(set(specs)) != len(specs):
        raise ValueError("План пуст или содержит одинаковые задания.")
    catalog = load_assignments(assignments)
    service = SubmissionService(InMemorySubmissionRepository())
    records: dict[str, StoredSubmission] = {}
    errors: list[tuple[int, str]] = []
    with source.open("rb") as stream:
        for number, line in enumerate(stream, start=1):
            try:
                record = service.accept(parse_line(line)).record
            except IntakeError as exc:
                errors.append((number, exc.code))
                continue
            records[record.submission.submission_id] = record
    tasks = []
    for spec in specs:
        if spec.submission_id not in records:
            raise ValueError("В плане отсутствует валидная сдача.")
        if spec.against is not None and spec.against not in records:
            raise ValueError("В плане отсутствует вторая валидная сдача.")
        assignment = catalog.get(records[spec.submission_id].submission.assignment_id)
        tasks.append(PlannedTask(spec, assignment, analyzer_version(spec.analyzer)))
    return Plan(run_id, policy, tuple(records.values()), tuple(tasks), tuple(errors))
