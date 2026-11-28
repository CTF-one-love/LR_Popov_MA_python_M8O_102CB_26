"""Ленивый конвейер read → validate → features на контрактах ЛР-1."""

import hashlib
import json
import tokenize
from collections.abc import Generator
from dataclasses import dataclass

from lab1.analysis_models import Assignment
from lab1.assignments import AssignmentCatalog
from lab1.errors import IntakeError, SchemaError, SubmissionConflictError
from lab1.hashing import submission_hash
from lab1.models import Submission
from lab1.parser import parse_line
from lab1.sources import SubmissionSource
from lab1.validation import validate_submission
from lab2.features.ast_features import ast_features
from lab2.features.tokens import read_tokens, token_features
from lab2.models import Features, IndexedSubmission, RecordError, TemplateInfo


def template_version(assignment: Assignment) -> str:
    """Получить стабильный отпечаток актуальной конфигурации шаблона."""
    payload = json.dumps(
        sorted(set(assignment.allowed_template_lines)), ensure_ascii=False
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_features(
    submission: Submission, assignment: Assignment
) -> IndexedSubmission:
    """Извлечь оба представления, сохраняя оригинальную нумерацию строк."""
    if submission.assignment_id != assignment.assignment_id:
        raise ValueError("Требования другого задания.")
    code = submission.code.replace("\r\n", "\n").replace("\r", "\n")
    allowed = set(assignment.allowed_template_lines)
    excluded = {
        number
        for number, line in enumerate(code.split("\n"), start=1)
        if line in allowed
    }
    try:
        tokens = read_tokens(code)
        token_result = token_features(tokens, excluded)
        ast_result, removed = ast_features(code, tokens, excluded)
    except tokenize.TokenError, SyntaxError, UnicodeError, RecursionError:
        # Без корректного потока токенов нельзя гарантировать нормализацию AST.
        token_result = Features({}, "Не удалось разобрать токены исходного кода.")
        ast_result = Features({}, "AST недоступен: ошибка токенизации.")
        removed = ()
    return IndexedSubmission(
        submission.submission_id,
        submission.student_id,
        submission.assignment_id,
        submission_hash(submission),
        template_version(assignment),
        TemplateInfo(tuple(sorted(excluded)), removed),
        token_result,
        ast_result,
    )


@dataclass(frozen=True, slots=True)
class Duplicate:
    """Повтор уже обработанной неизменной версии."""

    submission_id: str


# Исходная работа живёт только до формирования её признаков.
PipelineItem = IndexedSubmission | RecordError | Duplicate


def iter_features(
    source: SubmissionSource, catalog: AssignmentCatalog
) -> Generator[PipelineItem]:
    """Прочитать, проверить и обработать одну запись за раз.

    При досрочном выходе вызывающий код закрывает генератор через closing().
    Для контроля дубликатов хранится только ID и хеш, не исходный код.
    """
    seen: dict[str, str] = {}
    with source.open() as rows:
        for number, row in enumerate(rows, start=1):
            try:
                submission = validate_submission(parse_line(row))
                digest = submission_hash(submission)
                existing = seen.get(submission.submission_id)
                if existing is not None:
                    if existing != digest:
                        raise SubmissionConflictError()
                    yield Duplicate(submission.submission_id)
                    continue
                assignment = catalog.get(submission.assignment_id)
                if assignment is None:
                    raise SchemaError("assignment_id", "Неизвестное задание.")
                indexed = extract_features(submission, assignment)
                seen[submission.submission_id] = digest
            except IntakeError as exc:
                yield RecordError(number, exc.code, exc.field, exc.message)
            else:
                yield indexed
