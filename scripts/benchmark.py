"""Измерение стоимости приёма и повторной регистрации работ."""

import json
from statistics import median
from time import perf_counter

from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository

_COUNT = 1000
_REPEATS = 5


def benchmark() -> dict[str, int | float]:
    """Измерить медиану времени регистрации одного и того же набора сдач."""
    records = [
        {
            "submission_id": f"demo-{index}",
            "student_id": "student-demo",
            "assignment_id": "lab-1",
            "timestamp": "2026-01-01T09:00:00Z",
            "text": "Учебная работа.\n" * 10,
            "code": "print('demo')\n" * 10,
            "ai_declaration": {"used": False, "details": ""},
        }
        for index in range(_COUNT)
    ]
    new_times: list[float] = []
    repeat_times: list[float] = []
    for _ in range(_REPEATS):
        repository = InMemorySubmissionRepository()
        service = SubmissionService(repository)
        start = perf_counter()
        for record in records:
            service.accept(record)
        new_times.append((perf_counter() - start) * 1000)
        start = perf_counter()
        for record in records:
            service.accept(record)
        repeat_times.append((perf_counter() - start) * 1000)
        if len(repository) != _COUNT:
            raise RuntimeError("Повторный импорт изменил число принятых работ.")
    return {
        "records": _COUNT,
        "runs": _REPEATS,
        "accepted_median_ms": round(median(new_times), 3),
        "duplicate_median_ms": round(median(repeat_times), 3),
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
