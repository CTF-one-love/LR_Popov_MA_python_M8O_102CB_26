"""Команды постоянного хранения и повторного чтения истории."""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path

from lab1.analysis_models import AnalysisReport, Context
from lab1.assignments import load_assignments
from lab1.errors import IntakeError
from lab1.intake import SubmissionService
from lab1.parser import parse_json
from lab3.adapters import config_hash, prepare_lab1, prepare_similarity, prepare_slow
from lab3.executor import JobExecutor
from lab3.models import JobResult, JobStatus, Report
from lab3.repository import IdempotencyConflictError
from lab3.sqlite_repository import (
    SQLiteDatabase,
    SQLiteJobRepository,
    SQLiteSubmissionRepository,
)


def add_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Добавить команды этапа Б, сохранив batch этапа А."""
    for name, description in (
        ("submit", "Сохранить одну сдачу JSON."),
        ("analyze", "Выполнить и сохранить одну попытку анализа."),
        ("status", "Прочитать сохранённое состояние."),
        ("report", "Прочитать сохранённый отчёт."),
        ("history", "Показать историю попыток."),
        ("recover", "Завершить прерванные попытки."),
    ):
        command = commands.add_parser(name, help=description)
        command.add_argument("--db", type=Path, default=Path(".artifacts/lab3.sqlite3"))
        command.add_argument("--format", choices=("text", "json"), default="text")
        if name == "submit":
            command.add_argument("source", type=Path)
        elif name == "analyze":
            command.add_argument("submission_id")
            command.add_argument("--idempotency-key", required=True)
            command.add_argument(
                "--analyzer",
                choices=(
                    "length",
                    "template",
                    "ai-declaration",
                    "token",
                    "ast",
                    "slow",
                ),
                default="length",
            )
            command.add_argument(
                "--assignments", type=Path, default=Path("data/assignments.json")
            )
            command.add_argument("--against")
            command.add_argument("--timeout", type=float, default=5.0)
            command.add_argument("--delay", type=float, default=0.02)
            command.add_argument(
                "--mode", choices=("delay", "error", "hang"), default="delay"
            )
        elif name in ("status", "report"):
            command.add_argument("job_id")
        elif name == "history":
            command.add_argument("--submission-id")


def _emit(data: object, text: str, mode: str) -> None:
    print(
        json.dumps(data, ensure_ascii=False, default=str, indent=2)
        if mode == "json"
        else text
    )


def _job_text(result: JobResult) -> str:
    job = result.job
    return (
        f"Job ID: {job.job_id}\nСдача: {job.submission_id}\n"
        f"Анализатор: {job.analyzer_id}\nПопытка: {job.attempt_no}\n"
        f"Статус: {job.status.value}\nОшибка: {job.error_code or '—'}"
    )


def _analyze(
    args: argparse.Namespace,
    database: SQLiteDatabase,
    jobs: SQLiteJobRepository,
    submissions: SQLiteSubmissionRepository,
) -> int:
    with database.execution_guard():
        jobs.recover()
        record = submissions.get(args.submission_id)
        if record is None:
            raise KeyError(args.submission_id)
        if args.analyzer == "slow":
            task = prepare_slow(record, args.mode, args.delay)
        else:
            assignment = load_assignments(args.assignments).get(
                record.submission.assignment_id
            )
            if assignment is None:
                raise ValueError("Неизвестное задание.")
            if args.analyzer in ("token", "ast"):
                candidate = submissions.get(args.against) if args.against else None
                if candidate is None:
                    raise ValueError("Требуется сохранённая вторая сдача --against.")
                task = prepare_similarity(record, candidate, assignment, args.analyzer)
            else:
                task = prepare_lab1(
                    record, Context(assignment, submissions), args.analyzer
                )
        # Тайм-аут также часть конфигурации запроса запуска.
        task = replace(
            task,
            config_hash=config_hash(
                {
                    "adapter": task.config_hash,
                    "timeout_seconds": args.timeout,
                }
            ),
        )
        with JobExecutor(repository=jobs) as executor:
            job_id = executor.submit(
                task, args.timeout, idempotency_key=args.idempotency_key
            )
            result = executor.wait(job_id)
    _emit(asdict(result.job), _job_text(result), args.format)
    return int(result.job.status != JobStatus.SUCCEEDED)


def _report_text(report: Report) -> str:
    lines = [f"Версия анализатора: {report.analyzer_version}"]
    if isinstance(report, AnalysisReport):
        for item in report.rubric_feedback:
            lines.append(f"{item.criterion}: {item.message}")
        if report.similarity is not None:
            similarity = report.similarity
            lines.append(f"Совпадение с шаблоном: {similarity.ratio:.2%}")
            lines.append(similarity.explanation)
        for evidence in report.evidence:
            lines.append(
                f"{evidence.field}: строки {evidence.start_line}–{evidence.end_line}"
            )
    else:
        pair = report.pair
        score = "не определено" if pair.score is None else f"{pair.score:.2%}"
        lines.extend(
            [
                f"Сравнение с: {pair.right_id}",
                f"Метод: {pair.method}",
                f"Сходство: {score}",
                f"Основание: {pair.reason}",
                f"Общие признаки: {pair.intersection_size}; "
                f"объединение: {pair.union_size}",
                f"Совпадающих свидетельств: {len(pair.evidence)}",
            ]
        )
    lines.append("Для полного структурированного отчёта: --format json")
    return "\n".join(lines)


def _read(args: argparse.Namespace, jobs: SQLiteJobRepository) -> int:
    if args.command == "history":
        rows = [
            r
            for r in jobs.all()
            if args.submission_id is None or r.job.submission_id == args.submission_id
        ]
        _emit(
            [asdict(r.job) for r in rows],
            "\n\n".join(map(_job_text, rows)),
            args.format,
        )
        return 0
    result = jobs.get(args.job_id)
    if args.command == "status":
        _emit(asdict(result.job), _job_text(result), args.format)
        return 0
    if result.report is None:
        _emit({"error": "report_not_ready"}, "Отчёт отсутствует.", args.format)
        return 1
    payload = asdict(result.report)
    _emit(payload, _job_text(result) + "\n" + _report_text(result.report), args.format)
    return 0


def run_command(args: argparse.Namespace) -> int:
    """Открыть БД, выполнить операцию и вернуть предсказуемый код CLI."""
    try:
        database = SQLiteDatabase(args.db)
        submissions = SQLiteSubmissionRepository(database)
        jobs = SQLiteJobRepository(database)
        if args.command == "submit":
            result = SubmissionService(submissions).accept(
                parse_json(args.source.read_text(encoding="utf-8"))
            )
            payload = {
                "status": result.status.value,
                "submission_id": result.record.submission.submission_id,
                "submission_hash": result.record.submission_hash,
            }
            _emit(
                payload, f"{payload['status']}: {payload['submission_id']}", args.format
            )
            return 0
        if args.command == "analyze":
            return _analyze(args, database, jobs, submissions)
        if args.command == "recover":
            with database.execution_guard():
                count = jobs.recover()
            _emit({"recovered": count}, f"Прерванных попыток: {count}", args.format)
            return 0
        # При чтении не вмешиваемся в живой процесс. Если владельца нет,
        # незавершённые попытки предыдущего процесса однозначно помечаются failed.
        try:
            with database.execution_guard():
                jobs.recover()
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
        return _read(args, jobs)
    except (IdempotencyConflictError, IntakeError) as exc:
        code = exc.code if isinstance(exc, IntakeError) else "conflict"
        _emit({"error": code}, f"Ошибка: {code}", args.format)
        return 2
    except KeyError:
        _emit({"error": "not_found"}, "Объект не найден.", args.format)
        return 2
    except OSError, ValueError, sqlite3.Error, RuntimeError:
        _emit(
            {"error": "operation_failed"}, "Не удалось выполнить операцию.", args.format
        )
        return 2
