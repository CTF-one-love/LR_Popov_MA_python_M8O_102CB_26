"""CLI анализа сходства и проверки фиксированного учебного корпуса."""

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from contextlib import closing, nullcontext
from dataclasses import asdict
from pathlib import Path
from typing import TextIO, cast

from lab1.assignments import load_assignments
from lab1.errors import IntakeError
from lab1.sources import JSONLSource
from lab2.comparison import FeatureIndex
from lab2.corpus import load_labels
from lab2.models import IndexedSubmission, LineRange, Method, PairReport, RecordError
from lab2.pipeline import Duplicate, iter_features


def _index(corpus: Path, assignments: Path) -> tuple[FeatureIndex, dict[str, object]]:
    errors: list[RecordError] = []
    duplicate = 0
    token_errors = 0
    ast_errors = 0
    catalog = load_assignments(assignments)

    def items() -> Iterator[IndexedSubmission]:
        nonlocal duplicate, token_errors, ast_errors
        with closing(iter_features(JSONLSource(corpus), catalog)) as stream:
            for item in stream:
                if isinstance(item, RecordError):
                    errors.append(item)
                elif isinstance(item, Duplicate):
                    duplicate += 1
                else:
                    token_errors += item.token.error is not None
                    ast_errors += item.ast.error is not None
                    yield item

    index = FeatureIndex(items())
    return index, {
        "accepted": len(index),
        "duplicate": duplicate,
        "errors": [asdict(error) for error in errors],
        "token_errors": token_errors,
        "ast_errors": ast_errors,
        "repeated_versions": [asdict(group) for group in index.repeated_versions()],
    }


def _write(stream: TextIO, value: object) -> None:
    print(json.dumps(value, ensure_ascii=False), file=stream)


def _summary(summary: dict[str, object]) -> None:
    """Показать состояние корпуса независимо от выбранного анализатора."""
    print("=" * 60)
    print("ЛР-2 | АНАЛИЗ СХОДСТВА РАБОТ")
    print("=" * 60)
    errors = cast(list[dict[str, object]], summary["errors"])
    for label, value in (
        ("Принято сдач", summary["accepted"]),
        ("Дубликаты", summary["duplicate"]),
        ("Ошибки приёма", len(errors)),
        ("Ошибки токенизации", summary["token_errors"]),
        ("Ошибки AST", summary["ast_errors"]),
    ):
        print(f"{label + ':':<26}{value}")
    for error in errors:
        print(f"  Строка {error['line']}: {error['message']}")
    groups = cast(list[dict[str, object]], summary["repeated_versions"])
    for group in groups:
        print(f"\nПовторные версии: {group['student_id']} ({group['assignment_id']})")
        ids = cast(Sequence[str], group["submission_ids"])
        print("  " + ", ".join(ids))


def _ranges(ranges: Sequence[LineRange]) -> str:
    return (
        ", ".join(
            str(item.start_line)
            if item.start_line == item.end_line
            else f"{item.start_line}-{item.end_line}"
            for item in ranges
        )
        or "—"
    )


def _top_text(
    summary: dict[str, object],
    reports: Sequence[PairReport],
    submission_id: str,
    method: Method,
    *,
    details: bool,
) -> None:
    _summary(summary)
    print(f"\nСдача: {submission_id}")
    print(f"Метод: {method.upper()} | Кандидатов: {len(reports)}")
    if reports:
        print(f"Задание: {reports[0].assignment_id}")
        print(f"Версия анализатора: {reports[0].analyzer_version}")
        print(f"Версия шаблона: {reports[0].template_version}")
    print("-" * 60)
    print(f"{'№':>2}  {'Кандидат':<28} {'Score':>8} {'Общие':>7} {'Всего':>7}")
    for number, report in enumerate(reports, 1):
        score = "н/д" if report.score is None else f"{report.score:.2%}"
        print(
            f"{number:>2}  {report.right_id:<28} {score:>8} "
            f"{report.intersection_size:>7} {report.union_size:>7}"
        )
    if not reports:
        print("Нет кандидатов с определённым сходством.")
    if details:
        for report in reports:
            print(f"\nОснования: {report.right_id}")
            print(f"  {report.reason}")
            left_lines = report.left_template.matched_lines
            right_lines = report.right_template.matched_lines
            print(f"  Шаблон (исходная / кандидат): {left_lines} / {right_lines}")
            if method == "ast":
                left_ast = report.left_template.ast_excluded_lines
                right_ast = report.right_template.ast_excluded_lines
                print(f"  Исключено из AST: {left_ast} / {right_ast}")
            for number, item in enumerate(report.evidence, 1):
                print(f"  {number:>2}. {_ranges(item.left)} -> {_ranges(item.right)}")
    print("\nСходство признаков не является доказательством нарушения.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Анализ сходства учебных работ")
    parser.add_argument("--corpus", type=Path, default=Path("data/lab2/corpus.jsonl"))
    parser.add_argument(
        "--assignments", type=Path, default=Path("data/lab2/assignments.json")
    )
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser("compare", help="Поток допустимых пар в JSONL")
    compare.add_argument("--method", choices=("token", "ast"), required=True)
    compare.add_argument("--output", type=Path)
    top = sub.add_parser("top-k", help="Лучшие кандидаты для сдачи")
    top.add_argument("submission_id")
    top.add_argument("--method", choices=("token", "ast"), required=True)
    top.add_argument("--k", type=int, default=5)
    check = sub.add_parser("check-corpus", help="Проверить разметку и разбиение")
    check.add_argument("--directory", type=Path, default=Path("data/lab2"))
    for command in (top, check):
        command.add_argument("--format", choices=("text", "json"), default="text")
    top.add_argument("--details", action="store_true", help="Показать evidence")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Выполнить команду без исполнения анализируемого исходного кода."""
    args = _parser().parse_args(argv)
    try:
        index, summary = _index(args.corpus, args.assignments)
        if args.command == "check-corpus":
            if summary["errors"] or summary["duplicate"]:
                raise ValueError("Учебный корпус содержит ошибки или дубликаты.")
            labels = load_labels(args.directory, index)
            counts = {
                "labeled_pairs": len(labels),
                "template_pairs": sum(item.template_only for item in labels),
                "tuning_pairs": sum(item.split == "tuning" for item in labels),
                "evaluation_pairs": sum(item.split == "evaluation" for item in labels),
            }
            if args.format == "json":
                _write(sys.stdout, {**summary, **counts})
            else:
                _summary(summary)
                print("\nРазметка корпуса")
                for label, key in (
                    ("Размечено пар", "labeled_pairs"),
                    ("Пар с шаблоном", "template_pairs"),
                    ("Набор настройки", "tuning_pairs"),
                    ("Набор оценки", "evaluation_pairs"),
                ):
                    print(f"{label + ':':<26}{counts[key]}")
        elif args.command == "top-k":
            method = cast(Method, args.method)
            reports = index.top_k(args.submission_id, method, args.k)
            if args.format == "json":
                _write(sys.stdout, {**summary, "reports": [asdict(r) for r in reports]})
            else:
                _top_text(
                    summary, reports, args.submission_id, method, details=args.details
                )
        else:
            # Не перезаписывать корпус или предыдущий эксперимент по ошибке.
            if args.output is not None:
                args.output.parent.mkdir(parents=True, exist_ok=True)
            context = (
                args.output.open("x", encoding="utf-8", newline="\n")
                if args.output is not None
                else nullcontext(sys.stdout)
            )
            count = 0
            with context as stream:
                for report in index.pairs(cast(Method, args.method)):
                    _write(stream, asdict(report))
                    count += 1
            _write(sys.stderr, {**summary, "pairs": count})
        return 1 if summary["errors"] else 0
    except (OSError, ValueError, IntakeError, KeyError) as exc:
        _write(sys.stderr, {"error": str(exc)})
        return 2
