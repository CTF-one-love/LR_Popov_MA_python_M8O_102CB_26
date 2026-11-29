"""Измерить реальный ограниченный исполнитель с SQLite, включая транзакции."""

import argparse
import json
import platform
from dataclasses import asdict
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from lab1.intake import SubmissionService
from lab3.adapters import prepare_slow
from lab3.executor import JobExecutor
from lab3.models import JobStatus
from lab3.sqlite_repository import (
    SQLiteDatabase,
    SQLiteJobRepository,
    SQLiteSubmissionRepository,
)

ROOT = Path(__file__).resolve().parents[1]
JOBS = 20
DELAY = 0.03


def measure(workers: int) -> dict[str, float | int | bool]:
    """Одинаковый набор 20 сдач, разная только конкурентность."""
    with TemporaryDirectory() as tmp:
        db = SQLiteDatabase(Path(tmp) / "state.sqlite3")
        submissions = SQLiteSubmissionRepository(db)
        jobs = SQLiteJobRepository(db)
        service = SubmissionService(submissions)
        records = [
            service.accept(
                {
                    "submission_id": f"demo-{i}",
                    "student_id": f"student-{i}",
                    "assignment_id": "lab-1",
                    "timestamp": "2026-01-01T09:00:00Z",
                    "text": "Синтетическая сдача",
                    "code": "print(1)",
                    "ai_declaration": {"used": False, "details": ""},
                }
            ).record
            for i in range(JOBS)
        ]
        tasks = [prepare_slow(record, delay=DELAY) for record in records]
        start = perf_counter()
        with JobExecutor(workers, JOBS, repository=jobs) as executor:
            ids = [
                executor.submit(task, 10, idempotency_key=str(i))
                for i, task in enumerate(tasks)
            ]
        seconds = perf_counter() - start
        reopened = SQLiteJobRepository(SQLiteDatabase(db.path))
        results = [reopened.get(key) for key in ids]
        successes = sum(r.job.status == JobStatus.SUCCEEDED for r in results)
        equal = all(
            r.report is not None
            and asdict(r.report)
            == {
                "submission_id": record.submission.submission_id,
                "analyzer_id": "slow",
                "analyzer_version": "1.0.0",
                "rubric_feedback": (),
                "similarity": None,
                "evidence": (),
            }
            for r, record in zip(results, records, strict=True)
        )
        return {
            "seconds": seconds,
            "succeeded": successes,
            "errors": JOBS - successes,
            "equal": equal,
        }


def main() -> int:
    """Записать только фактические измерения в локальные артефакты."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("Требуется не менее трёх прогонов.")
    rows = []
    ok = True
    lines = [
        "# Измерения ЛР-3Б: исполнитель и SQLite",
        "",
        f"- Python: {platform.python_version()}; ОС: {platform.system()}",
        f"- Заданий: {JOBS}; задержка: {DELAY} с; прогонов: {args.runs}.",
        "",
        "| Исполнителей | Wall time, мс | Jobs/s | Ошибок |",
        "|---:|---:|---:|---:|",
    ]
    for workers in (1, 3):
        runs = [measure(workers) for _ in range(args.runs)]
        ms = median(float(r["seconds"]) for r in runs) * 1000
        throughput = median(JOBS / float(r["seconds"]) for r in runs)
        errors = sum(int(r["errors"]) for r in runs)
        ok &= errors == 0 and all(r["equal"] for r in runs)
        rows.append(
            {
                "workers": workers,
                "runs": runs,
                "median_ms": ms,
                "throughput": throughput,
                "errors": errors,
            }
        )
        lines.append(f"| {workers} | {ms:.3f} | {throughput:.3f} | {errors} |")
    lines.extend(
        [
            "",
            "Время включает постановку, транзакции, исполнение и закрытие пула.",
            "Подготовка сдач и контрольное чтение после закрытия не входят в замер.",
            "Режим 1 worker — последовательный контроль; 3 worker — конкурентный.",
            "Отчёты проверены после повторного открытия SQLite.",
            f"Контроль результатов: {'PASS' if ok else 'FAIL'}.",
            "",
        ]
    )
    path = ROOT / ".artifacts/reports/lab3/stage-b-performance-results.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    (ROOT / ".artifacts/lab3-stage-b-performance.json").write_text(
        json.dumps(rows, indent=2),
        encoding="utf-8",
    )
    print("\n".join(lines))
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
