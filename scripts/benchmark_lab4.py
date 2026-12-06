"""Измерения нормального режима, повторов и восстановления CLI после crash."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / ".artifacts/reports/lab4/stage-a-performance-results.md"


def _call(db: Path, *args: str) -> tuple[int, str, float]:
    start = perf_counter()
    result = subprocess.run(
        [sys.executable, "-m", "lab4", *args, "--db", str(db)],
        cwd=ROOT,
        env=dict(os.environ, PYTHONUTF8="1"),
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    return result.returncode, result.stdout, (perf_counter() - start) * 1000


def _case(path: Path, mode: str, size: int) -> dict[str, float | int]:
    source = path / "submissions.jsonl"
    config = path / "plan.json"
    db = path / "bench.sqlite3"
    rows = [
        {
            "submission_id": f"bench-{i}",
            "student_id": f"synthetic-{i}",
            "assignment_id": "lab-1",
            "timestamp": "2026-01-01T00:00:00Z",
            "text": "Synthetic",
            "code": "x = 1",
            "ai_declaration": {"used": False, "details": ""},
        }
        for i in range(size)
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    config.write_text(
        json.dumps(
            {
                "run_id": "benchmark",
                "policy": {
                    "max_attempts": 3,
                    "initial_delay": 0.01,
                    "max_delay": 0.02,
                    "jitter_ratio": 0,
                },
                "jobs": [
                    {
                        "submission_id": row["submission_id"],
                        "analyzer": "fault",
                        "mode": "transient" if mode == "retry" and i % 2 == 0 else "ok",
                    }
                    for i, row in enumerate(rows)
                ],
            }
        ),
        encoding="utf-8",
    )
    command = (
        "run",
        "--config",
        str(config),
        "--source",
        str(source),
        "--assignments",
        str(ROOT / "data/assignments.json"),
        "--format",
        "json",
    )
    if mode in ("before-save", "after-save"):
        code, _, initial_ms = _call(db, *command, "--crash", mode)
        if code != (73 if mode == "before-save" else 74):
            raise RuntimeError("Не подтверждена точка отказа.")
        code, output, elapsed = _call(db, "resume", "benchmark", "--format", "json")
    else:
        code, output, elapsed = _call(db, *command)
        initial_ms = 0.0
    if code != 0:
        raise RuntimeError("Нагрузочный сценарий завершился ошибкой.")
    result = json.loads(output)
    expected = {
        "normal": 0,
        "retry": (size + 1) // 2,
        "before-save": 1,
        "after-save": 0,
    }[mode]
    if result["statuses"]["succeeded"] != size or result["retries"] != expected:
        raise RuntimeError("Не совпадают контрольные счётчики.")
    # Проверка реальных канонических отчётов, а не только статусных счётчиков.
    from lab4.journal import Journal

    journal = Journal(db)
    for job in journal.jobs("benchmark"):
        journal.report(job.job_id)
    with journal.database.transaction() as conn:
        count = conn.execute("SELECT count(*) FROM lab4_reports").fetchone()[0]
    if count != size:
        raise RuntimeError("Не совпадает количество отчётов.")
    return {
        "wall_ms": elapsed,
        "initial_crash_ms": initial_ms,
        "reports": count,
        "retries": expected,
        "errors": 0,
    }


def main() -> int:
    """Сохранить локальные измерения без перезаписи исторических документов."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=20)
    parser.add_argument("--stage-b", action="store_true")
    args = parser.parse_args()
    report = (
        REPORT.with_name("stage-b-performance-results.md") if args.stage_b else REPORT
    )
    if not 1 <= args.runs <= 20 or not 1 <= args.jobs <= 100:
        parser.error("runs: 1–20; jobs: 1–100")
    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)
    results = {}
    for mode in ("normal", "retry", "before-save", "after-save"):
        values = []
        for _ in range(args.runs):
            with tempfile.TemporaryDirectory() as directory:
                values.append(_case(Path(directory), mode, args.jobs))
        results[mode] = values
    lines = [
        "# ЛР-4 — измерения надёжного конвейера",
        "",
        f"- Python: {platform.python_version()}",
        f"- ОС: {platform.platform()}",
        f"- Заданий: {args.jobs}; прогонов каждого режима: {args.runs}.",
        "- SQLite, отдельный процесс CLI, новая БД на каждый прогон.",
        "- У половины заданий retry временный отказ на первой попытке.",
        "- Backoff 10 мс, jitter отключён для сопоставимости.",
        "",
        "| Режим | Wall / resume, мс | Crash до resume, мс | Jobs/sec | "
        "Повторы | Ошибки | Отчёты |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, values in results.items():
        elapsed = statistics.median(v["wall_ms"] for v in values)
        initial = statistics.median(v["initial_crash_ms"] for v in values)
        lines.append(
            f"| {mode} | {elapsed:.3f} | {initial:.3f} | "
            f"{args.jobs * 1000 / elapsed:.3f} | {values[0]['retries']} | "
            f"0 | {args.jobs} |"
        )
    lines.extend(
        [
            "",
            "В crash-режимах wall — полный новый процесс resume, включая запуск.",
            "Jobs/sec — число итоговых отчётов "
            "на время измеряемого вызова, не CPU rate.",
            "Время аварийного первого процесса приведено отдельно; строки не являются",
            "сравнением чистой скорости анализаторов. "
            "Все режимы включают журналирование.",
            "",
            "## Все прогоны",
            "",
            "```json",
            json.dumps(results, indent=2),
            "```",
            "",
            "**Контроль: PASS**",
            "",
        ]
    )
    report.write_text("\n".join(lines), encoding="utf-8")
    print(report.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
