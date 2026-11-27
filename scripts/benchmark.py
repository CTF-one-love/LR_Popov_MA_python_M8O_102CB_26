"""Измерение стоимости приёма, повторной регистрации и анализа работ."""

import json
from statistics import median
from time import perf_counter

from lab1.analysis import AnalysisService
from lab1.analysis_models import Assignment, Context
from lab1.composition import build_registry
from lab1.intake import SubmissionService
from lab1.models import Submission
from lab1.repository import InMemorySubmissionRepository

_COUNT = 1000
_REPEATS = 5


def benchmark() -> dict[str, int | float]:
    """Измерить медианы приёма и двух анализаторов на одном наборе сдач."""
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
    length_times: list[float] = []
    template_times: list[float] = []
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

        submissions: list[Submission] = []
        for index in range(_COUNT):
            stored = repository.get(f"demo-{index}")
            if stored is None:
                raise RuntimeError("Принятая сдача не найдена.")
            submissions.append(stored.submission)
        assignment = Assignment("lab-1", "Учебный пример", ("print('demo')",))
        context = Context(assignment, repository)
        analysis = AnalysisService(build_registry())
        # Отдельные замеры не включают подготовку данных или файловый ввод-вывод.
        start = perf_counter()
        length_reports = [analysis.analyze("length", s, context) for s in submissions]
        length_times.append((perf_counter() - start) * 1000)
        start = perf_counter()
        template_reports = [
            analysis.analyze("template", s, context) for s in submissions
        ]
        template_times.append((perf_counter() - start) * 1000)
        if len(length_reports) != _COUNT or any(
            r.similarity is None or r.similarity.matched_lines != 10
            for r in template_reports
        ):
            raise RuntimeError("Некорректный результат анализа при измерении.")
    return {
        "records": _COUNT,
        "runs": _REPEATS,
        "accepted_median_ms": round(median(new_times), 3),
        "duplicate_median_ms": round(median(repeat_times), 3),
        "length_median_ms": round(median(length_times), 3),
        "template_median_ms": round(median(template_times), 3),
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
