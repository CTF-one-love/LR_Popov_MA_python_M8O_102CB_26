"""Последовательные измерения исходного и оптимизированного top-k."""

import argparse
import cProfile
import json
import platform
import pstats
import random
import statistics
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from io import StringIO
from pathlib import Path

from lab2.cli import _index
from lab2.comparison import FeatureIndex, compare, eligible
from lab2.models import Method, PairReport

ROOT = Path(__file__).resolve().parents[1]
SEED = 2026
METHODS: tuple[Method, ...] = ("token", "ast")


def baseline(index: FeatureIndex, ids: list[str], method: Method) -> list[PairReport]:
    """Повторить алгоритм этапа А: отчёт для каждого допустимого кандидата."""
    left = index.get(ids[0])
    reports = []
    for sid in ids:
        right = index.get(sid)
        if eligible(left, right):
            report = compare(left, right, method)
            if report.score is not None:
                reports.append(report)
    reports.sort(key=lambda item: (-(item.score or 0.0), item.right_id))
    return reports[:5]


def generate(path: Path, size: int) -> list[str]:
    """Создать отдельный нагрузочный JSONL, не используемый для качества."""
    rng = random.Random(SEED)
    ids = []
    with path.open("w", encoding="utf-8") as stream:
        for i in range(size):
            sid = f"load-{i:05d}"
            ids.append(sid)
            value = rng.randrange(100)
            code = (
                f"def solve(xs):\n    total = {value}\n"
                "    for x in xs:\n        total += x\n    return total\n"
            )
            row = {
                "submission_id": sid,
                "student_id": sid,
                "assignment_id": "lab2-sum",
                "timestamp": "2026-01-01T00:00:00Z",
                "text": "",
                "code": code,
                "ai_declaration": {"used": False, "details": ""},
            }
            stream.write(json.dumps(row) + "\n")
    return ids


def measure(action: Callable[[], object], runs: int) -> dict[str, object]:
    """Раздельно измерить время и пик Python-аллокаций без влияния трассировки."""
    times, peaks = [], []
    for _ in range(runs):
        start = time.perf_counter()
        action()
        times.append(time.perf_counter() - start)
        tracemalloc.start()
        try:
            action()
            peaks.append(tracemalloc.get_traced_memory()[1])
        finally:
            tracemalloc.stop()
    return {
        "seconds": times,
        "peak_bytes": peaks,
        "median_seconds": statistics.median(times),
        "median_peak_bytes": statistics.median(peaks),
    }


def benchmark_size(directory: Path, size: int, runs: int) -> tuple[dict, list[str]]:
    """Измерить один фиксированный размер и сверить полные отчёты."""
    path = directory / "load.jsonl"
    ids = generate(path, size)

    def build() -> FeatureIndex:
        index, summary = _index(path, ROOT / "data/lab2/assignments.json")
        if len(index) != size or summary["errors"]:
            raise ValueError("Ошибка нагрузочного корпуса.")
        return index

    index = build()

    def before() -> object:
        return [baseline(index, ids, method) for method in METHODS]

    def after() -> object:
        return [index.top_k(ids[0], method, 5) for method in METHODS]

    if before() != after():
        raise AssertionError("Оптимизация изменила отчёты.")
    row = {
        "size": size,
        "index": measure(build, runs),
        "before": measure(before, runs),
        "after": measure(after, runs),
    }
    profile_lines: list[str] = []
    if size == 1000:
        for name, action in (("before", before), ("after", after)):
            profiler = cProfile.Profile()
            profiler.runcall(action)
            stream = StringIO()
            pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
                "cumulative"
            ).print_stats(20)
            profile_lines.extend([name, stream.getvalue()])
    return row, profile_lines


def main() -> int:
    """Проверить эквивалентность выдачи и записать измерения и профиль."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("Требуется минимум три прогона.")
    artifacts = ROOT / ".artifacts"
    artifacts.mkdir(exist_ok=True)
    results = []
    profile_lines = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in (100, 1000, 5000):
            row, profile = benchmark_size(Path(tmp), size, args.runs)
            results.append(row)
            profile_lines.extend(profile)
            print(f"Измерено: {size} записей", flush=True)
    environment = {
        "python": platform.python_version(),
        "os": platform.system(),
        "machine": platform.machine(),
        "seed": SEED,
        "runs": args.runs,
        "k": 5,
        "queries": 1,
        "methods": METHODS,
    }
    (artifacts / "lab2-performance.json").write_text(
        json.dumps({"environment": environment, "results": results}, indent=2),
        encoding="utf-8",
    )
    (artifacts / "lab2-profile.txt").write_text(
        "\n".join(profile_lines), encoding="utf-8"
    )
    lines = [
        "# Производительность ЛР-2",
        "",
        str(environment),
        "",
        "Индекс: чтение JSONL, валидация и оба представления. Top-k: один запрос "
        "к готовому индексу, оба метода, k=5. Пик — Python-аллокации, не RSS. "
        "Время и память измерены отдельными прогонами.",
        "",
        "| Записей | Этап | Медиана, мс | Пик, MiB |",
        "|---:|---|---:|---:|",
    ]
    for row in results:
        for name in ("index", "before", "after"):
            value = row[name]
            lines.append(
                f"| {row['size']} | {name} | "
                f"{value['median_seconds'] * 1000:.3f} | "
                f"{value['median_peak_bytes'] / 1048576:.3f} |"
            )
    lines.extend(["", "## Все прогоны", ""])
    for row in results:
        for name in ("index", "before", "after"):
            value = row[name]
            lines.append(
                f"- {row['size']} / {name}: секунды {value['seconds']}; "
                f"байты {value['peak_bytes']}."
            )
    lines.extend(
        [
            "",
            "## cProfile (1000 записей)",
            "",
            "```text",
            *profile_lines,
            "```",
            "",
            "Результаты before/after полностью совпали. "
            "Не измеряется полный перебор всех пар или конкурентность.",
        ]
    )
    report_path = artifacts / "reports/lab2/performance-results.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:19]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
