"""Консольный интерфейс приёма и анализа лабораторных работ."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from lab1.analysis import AnalysisError, AnalysisService
from lab1.assignments import load_assignments
from lab1.composition import build_registry
from lab1.errors import IntakeError
from lab1.importer import import_file
from lab1.intake import SubmissionService
from lab1.pipeline import analyze_source
from lab1.repository import InMemorySubmissionRepository
from lab1.sources import JSONLSource


def _import(path: Path) -> int:
    service = SubmissionService(InMemorySubmissionRepository())
    try:
        report = import_file(path, service)
    except OSError:
        print("Не удалось прочитать файл сдач.", file=sys.stderr)
        return 2
    # ASCII-экранирование сохраняет валидный JSON даже в старой Windows-консоли.
    print(json.dumps(asdict(report), indent=2))
    return 1 if report.errors else 0


def _analyze(path: Path, catalog: Path, analyzer_ids: tuple[str, ...]) -> int:
    registry = build_registry()
    try:
        for analyzer_id in analyzer_ids:
            registry.require(analyzer_id)
        assignments = load_assignments(catalog)
        report = analyze_source(
            JSONLSource(path),
            InMemorySubmissionRepository(),
            assignments,
            AnalysisService(registry),
            analyzer_ids,
        )
    except AnalysisError as exc:
        print(exc.message, file=sys.stderr)
        return 2
    except OSError, UnicodeError, IntakeError:
        print("Не удалось прочитать сдачи или каталог заданий.", file=sys.stderr)
        return 2
    print(json.dumps(asdict(report), indent=2))
    return 1 if report.intake.errors or report.analysis_errors else 0


def main(argv: list[str] | None = None) -> int:
    """Выполнить команду; 0 — успех, 1 — ошибки записей, 2 — ошибка запуска."""
    parser = argparse.ArgumentParser(prog="lab1")
    subparsers = parser.add_subparsers(dest="command", required=True)
    command = subparsers.add_parser("import", help="Принять сдачи из JSONL")
    command.add_argument("file", type=Path, help="Путь к файлу JSONL")
    analyze = subparsers.add_parser("analyze", help="Принять и проанализировать сдачи")
    analyze.add_argument("file", type=Path, help="Путь к файлу JSONL")
    analyze.add_argument("--assignments", required=True, type=Path)
    analyze.add_argument("--analyzer", action="append", help="ID анализатора")
    args = parser.parse_args(argv)
    if args.command == "import":
        return _import(args.file)
    analyzer_ids = tuple(dict.fromkeys(args.analyzer or ("length", "template")))
    return _analyze(args.file, args.assignments, analyzer_ids)
