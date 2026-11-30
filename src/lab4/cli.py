"""Команды запуска, восстановления и диагностики ЛР-4А."""

import argparse
import json
import os
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from lab1.errors import IntakeError
from lab3.serialization import dump_report
from lab4.diagnostics import render_summary, summarize
from lab4.journal import Journal
from lab4.pipeline import Pipeline
from lab4.planning import load_plan


def main(argv: Sequence[str] | None = None) -> int:
    """Запустить локальный конвейер; сбои возвращают ненулевой exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "resume", "diagnostics", "logs", "report"):
        sub = commands.add_parser(name)
        sub.add_argument("--db", type=Path, default=Path(".artifacts/lab4.sqlite3"))
        if name == "run":
            sub.add_argument("--config", type=Path, required=True)
            sub.add_argument("--source", type=Path, required=True)
            sub.add_argument("--assignments", type=Path, required=True)
        elif name == "report":
            sub.add_argument("job_id")
        else:
            sub.add_argument("run_id")
        if name in ("run", "resume"):
            sub.add_argument("--crash", choices=("before-save", "after-save"))
        if name in ("run", "resume", "diagnostics"):
            sub.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        journal = Journal(args.db)
        if args.command == "report":
            print(dump_report(journal.report(args.job_id)))
            return 0
        if args.command == "logs":
            for event in journal.events(args.run_id):
                print(json.dumps(event, ensure_ascii=False))
            return 0
        if args.command in ("run", "resume"):

            def crash(point: str) -> None:
                if point == args.crash:
                    # Тестовая авария без finally, flush и нормального закрытия.
                    os._exit(73 if point == "before-save" else 74)

            plan = (
                load_plan(args.config, args.source, args.assignments)
                if args.command == "run"
                else None
            )
            run_id = plan.run_id if plan is not None else args.run_id
            Pipeline(journal, crash=crash).run(run_id, plan)
        else:
            run_id = args.run_id
        summary = summarize(journal, run_id)
        print(
            json.dumps(summary, ensure_ascii=False, indent=2)
            if args.format == "json"
            else render_summary(summary)
        )
        if args.command == "diagnostics":
            return 0
        return int(
            bool(summary["intake_errors"])
            or any(
                value
                for key, value in summary["statuses"].items()
                if key != "succeeded"
            )
        )
    except ValueError, TypeError, IntakeError, KeyError, OSError, sqlite3.Error:
        # Не показывать произвольный путь, пользовательский текст или SQL exception.
        print("Ошибка входных данных, состояния или хранилища.", file=sys.stderr)
        return 2
