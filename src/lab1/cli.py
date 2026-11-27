"""Консольный интерфейс приёма лабораторных работ."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from lab1.importer import import_file
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository


def main(argv: list[str] | None = None) -> int:
    """Выполнить импорт и напечатать JSON-отчёт в stdout.

    Коды выхода: 0 — все строки приняты или повторены;
    1 — есть отклонённые строки; 2 — ошибка запуска или чтения файла.
    """
    parser = argparse.ArgumentParser(prog="lab1")
    subparsers = parser.add_subparsers(dest="command", required=True)
    command = subparsers.add_parser("import", help="Принять сдачи из JSONL")
    command.add_argument("file", type=Path, help="Путь к файлу JSONL")
    args = parser.parse_args(argv)
    service = SubmissionService(InMemorySubmissionRepository())
    try:
        report = import_file(args.file, service)
    except OSError:
        print("Не удалось прочитать файл сдач.", file=sys.stderr)
        return 2
    # ASCII-экранирование сохраняет валидный JSON даже в старой Windows-консоли.
    print(json.dumps(asdict(report), indent=2))
    return 1 if report.errors else 0
