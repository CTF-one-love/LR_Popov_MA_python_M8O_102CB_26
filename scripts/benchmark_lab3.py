"""Сравнение режимов исполнения на одинаковых синтетических нагрузках."""

import argparse
import json
import multiprocessing
import platform
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter, sleep

from lab1.analysis_models import Assignment
from lab1.models import AIDeclaration, Submission
from lab2.comparison import compare
from lab2.models import Method
from lab2.pipeline import extract_features

ROOT = Path(__file__).resolve().parents[1]
JOBS = 20
WORKERS = 3
DELAY = 0.03
LINES = 100
REPEATS = 3


def _io(_: int) -> int:
    sleep(DELAY)
    return 1


def _cpu(number: int) -> int:
    # Синтетический Python-код только разбирается, не исполняется.
    code = "\n".join(f"v{i} = {i + number} + {i}" for i in range(LINES))
    assignment = Assignment("benchmark", "CPU", ())
    a = Submission(
        "a",
        "a",
        "benchmark",
        datetime(2026, 1, 1, tzinfo=UTC),
        "",
        code,
        AIDeclaration(False, ""),
    )
    b = Submission("b", "b", "benchmark", a.timestamp, "", code, a.ai_declaration)
    total = 0
    methods: tuple[Method, ...] = ("token", "ast")
    for _ in range(REPEATS):
        left = extract_features(a, assignment)
        right = extract_features(b, assignment)
        for method in methods:
            result = compare(left, right, method)
            if result.score != 1.0:
                raise ValueError("Некорректный результат контрольного сравнения.")
            total += result.intersection_size
    return total


@dataclass(frozen=True)
class Measurement:
    """Один прогон, включая создание и закрытие пула."""

    seconds: float
    succeeded: int
    errors: int
    checksum: int


def measure(fn: Callable[[int], int], mode: str) -> Measurement:
    """Измерить весь пакет на одном и том же наборе входов."""
    start = perf_counter()
    values: list[int] = []
    errors = 0
    if mode == "sequential":
        for number in range(JOBS):
            try:
                values.append(fn(number))
            except Exception:
                errors += 1
    else:
        pool = (
            ThreadPoolExecutor(WORKERS)
            if mode == "threads"
            else ProcessPoolExecutor(
                WORKERS, mp_context=multiprocessing.get_context("spawn")
            )
        )
        with pool:
            futures = [pool.submit(fn, number) for number in range(JOBS)]
            for future in futures:
                try:
                    values.append(future.result())
                except Exception:
                    errors += 1
    return Measurement(perf_counter() - start, len(values), errors, sum(values))


def main() -> int:
    """Сохранить фактические прогоны, медианы и контроль результатов."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("Необходимо минимум три прогона.")
    rows = []
    all_ok = True
    for name, fn, concurrent_mode in (
        ("I/O", _io, "threads"),
        ("CPU", _cpu, "processes"),
    ):
        expected: int | None = None
        for mode in ("sequential", concurrent_mode):
            runs = [measure(fn, mode) for _ in range(args.runs)]
            if expected is None:
                expected = runs[0].checksum
            all_ok &= all(
                r.errors == 0 and r.succeeded == JOBS and r.checksum == expected
                for r in runs
            )
            rows.append(
                {
                    "load": name,
                    "mode": mode,
                    "runs": [asdict(r) for r in runs],
                    "median_ms": median(r.seconds for r in runs) * 1000,
                    "throughput": median(r.succeeded / r.seconds for r in runs),
                    "errors": sum(r.errors for r in runs),
                }
            )
    env = {
        "python": platform.python_version(),
        "os": platform.system(),
        "machine": platform.machine(),
        "jobs": JOBS,
        "workers": WORKERS,
        "runs": args.runs,
        "delay_seconds": DELAY,
        "code_lines": LINES,
        "cpu_repeats": REPEATS,
        "process_start": "spawn",
    }
    artifacts = ROOT / ".artifacts"
    artifacts.mkdir(exist_ok=True)
    (artifacts / "lab3-performance.json").write_text(
        json.dumps({"environment": env, "measurements": rows}, indent=2),
        encoding="utf-8",
    )
    lines = [
        "# Измерения ЛР-3А",
        "",
        *[f"- {k}: {v}" for k, v in env.items()],
        "",
        "| Нагрузка | Режим | Медиана, мс | jobs/s | Ошибок за все прогоны |",
        "|---|---|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['load']} | {row['mode']} | {row['median_ms']:.3f} | "
            f"{row['throughput']:.3f} | {row['errors']} |"
        )
    lines.extend(
        [
            "",
            "Время включает запуск и закрытие пула; throughput — медиана по прогонам.",
            "I/O — искусственная задержка; "
            "CPU — реальные tokenize/AST и сравнение ЛР-2.",
            "Сравниваются модели исполнения, а не накладные расходы очереди.",
            "Потоки выбраны для коротких sync-адаптеров "
            "и управляемого ожидания; процессы",
            "исследуются отдельно. Ускорение зависит "
            "от CPU, размера задач и старта spawn.",
            f"Контроль равенства результатов: {'PASS' if all_ok else 'FAIL'}.",
            "",
        ]
    )
    report = "\n".join(lines)
    report_path = artifacts / "reports/lab3/performance-results.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    print(report)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
