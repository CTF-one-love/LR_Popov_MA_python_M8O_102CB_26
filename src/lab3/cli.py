"""Пакетный CLI исполнителя с текстовым и машинно-читаемым выводом."""

import argparse
import json
from dataclasses import asdict
from math import isfinite
from pathlib import Path

from lab1.analysis_models import Context
from lab1.assignments import load_assignments
from lab1.errors import IntakeError
from lab3.adapters import (
    PreparedAnalysis,
    prepare_lab1,
    prepare_similarity,
    prepare_slow,
)
from lab3.errors import QueueFullError
from lab3.executor import JobExecutor
from lab3.models import JobStatus
from lab3.persistent_cli import add_commands, run_command
from lab3.service import load_batch


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Требуется положительное целое число.")
    return number


def _positive_float(value: str) -> float:
    number = float(value)
    if not isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Требуется конечное положительное число.")
    return number


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    batch = commands.add_parser("batch", help="Принять пакет и запустить анализ.")
    batch.add_argument("source", type=Path)
    batch.add_argument(
        "--assignments", type=Path, default=Path("data/assignments.json")
    )
    batch.add_argument(
        "--analyzer",
        choices=("length", "template", "ai-declaration", "token", "ast", "slow"),
        default="length",
    )
    batch.add_argument("--against", help="ID второй сдачи для token/ast.")
    batch.add_argument("--concurrency", type=_positive_int, default=3)
    batch.add_argument("--queue-limit", type=_positive_int, default=100)
    batch.add_argument("--timeout", type=_positive_float, default=5.0)
    batch.add_argument("--mode", choices=("delay", "error", "hang"), default="delay")
    batch.add_argument("--delay", type=_positive_float, default=0.02)
    batch.add_argument("--format", choices=("text", "json"), default="text")
    add_commands(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Запустить пакет и вернуть ненулевой код при отказе или ошибке задания."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command != "batch":
        return run_command(args)
    if args.analyzer in ("token", "ast") and not args.against:
        parser.error("Для token/ast требуется --against.")
    try:
        batch = load_batch(args.source)
        catalog = load_assignments(args.assignments)
        candidate = batch.repository.get(args.against) if args.against else None
        if args.analyzer in ("token", "ast") and candidate is None:
            raise ValueError("Не найдена вторая сдача.")
    except OSError, IntakeError, ValueError:
        print("Не удалось загрузить пакет или требования задания.")
        return 2
    rejected: list[dict[str, str]] = []
    skipped = 0
    with JobExecutor(args.concurrency, args.queue_limit) as executor:
        for record in batch.records:
            submission = record.submission
            assignment = catalog.get(submission.assignment_id)
            task: PreparedAnalysis
            if args.analyzer == "slow":
                task = prepare_slow(record, args.mode, args.delay)
            elif assignment is None:
                rejected.append(
                    {
                        "submission_id": submission.submission_id,
                        "code": "unknown_assignment",
                    }
                )
                continue
            elif args.analyzer in ("token", "ast"):
                assert candidate is not None
                other = candidate.submission
                if (
                    submission.assignment_id != other.assignment_id
                    or submission.student_id == other.student_id
                    or submission.submission_id == other.submission_id
                ):
                    skipped += 1
                    continue
                task = prepare_similarity(record, candidate, assignment, args.analyzer)
            else:
                task = prepare_lab1(
                    record, Context(assignment, batch.repository), args.analyzer
                )
            try:
                executor.submit(task, args.timeout)
            except QueueFullError:
                rejected.append(
                    {"submission_id": submission.submission_id, "code": "queue_full"}
                )
    results = executor.results()
    counts = {
        status.value: sum(r.job.status == status for r in results)
        for status in JobStatus
    }
    if args.format == "json":
        print(
            json.dumps(
                {
                    "accepted": len(batch.records),
                    "duplicate": batch.duplicates,
                    "errors": [asdict(error) for error in batch.errors],
                    "rejected": rejected,
                    "skipped": skipped,
                    "counts": counts,
                    "jobs": [asdict(result) for result in results],
                },
                ensure_ascii=False,
                default=str,
                indent=2,
            )
        )
    else:
        print("ЛР-3 | ИСПОЛНИТЕЛЬ ЗАДАНИЙ")
        print(
            f"Принято: {len(batch.records)}; дубликаты: {batch.duplicates}; "
            f"ошибки приёма: {len(batch.errors)}"
        )
        print(f"Лимит исполнителей: {args.concurrency}; очередь: {args.queue_limit}")
        print(f"{'Job ID':8} {'Сдача':27} {'Анализатор':16} {'Статус':12} мс")
        for result in results:
            job = result.job
            elapsed = (
                (job.finished_at - job.started_at).total_seconds() * 1000
                if job.finished_at and job.started_at
                else 0.0
            )
            print(
                f"{job.job_id[:8]:8} {job.submission_id:27} {job.analyzer_id:16} "
                f"{job.status.value:12} {elapsed:.2f}"
            )
            if job.error_code:
                print(f"  {job.error_code}: {job.error_message}")
        for item in rejected:
            print(f"Отказ: {item['submission_id']} — {item['code']}")
        for error in batch.errors:
            print(f"Строка {error.line}: {error.code} ({error.field})")
        print("Итог: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        print(f"Отклонено: {len(rejected)}; исключено из сравнения: {skipped}")
    return int(
        bool(
            batch.errors
            or rejected
            or any(result.job.status != JobStatus.SUCCEEDED for result in results)
        )
    )
