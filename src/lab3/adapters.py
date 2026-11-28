"""Адаптация синхронных анализаторов без выполнения студенческого кода."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Literal

from lab1.analysis import AnalysisService
from lab1.analysis_models import AnalysisReport, Assignment, Context
from lab1.composition import build_registry
from lab1.models import StoredSubmission
from lab2.comparison import ANALYZER_VERSION, compare
from lab2.models import Method
from lab2.pipeline import extract_features
from lab3.cancellation import CancellationToken
from lab3.models import Report, SimilarityReport


@dataclass(frozen=True, slots=True)
class PreparedAnalysis:
    """Вход задания, отпечаток конфигурации и синхронная операция."""

    record: StoredSubmission
    analyzer_id: str
    config_hash: str
    run: Callable[[CancellationToken], Report]


def config_hash(payload: object) -> str:
    """Получить стабильный SHA-256 конфигурации адаптера."""
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def prepare_lab1(
    record: StoredSubmission, context: Context, analyzer_id: str
) -> PreparedAnalysis:
    """Вызвать зарегистрированный анализатор ЛР-1 в рабочем потоке."""
    registry = build_registry()
    registry.require(analyzer_id)
    if record.submission.assignment_id != context.assignment.assignment_id:
        raise ValueError("Требования другого задания.")
    service = AnalysisService(registry)

    def run(token: CancellationToken) -> AnalysisReport:
        token.checkpoint()
        result = service.analyze(analyzer_id, record.submission, context)
        token.checkpoint()
        return result

    digest = config_hash(
        {
            "analyzer": analyzer_id,
            "version": "1.0.0",
            "assignment": asdict(context.assignment),
        }
    )
    return PreparedAnalysis(record, analyzer_id, digest, run)


def prepare_similarity(
    record: StoredSubmission,
    candidate: StoredSubmission,
    assignment: Assignment,
    method: Method,
) -> PreparedAnalysis:
    """Сравнить две принятые версии через неизменённые алгоритмы ЛР-2."""
    left, right = record.submission, candidate.submission
    if (
        left.assignment_id != assignment.assignment_id
        or right.assignment_id != assignment.assignment_id
        or left.student_id == right.student_id
        or left.submission_id == right.submission_id
    ):
        raise ValueError("Недопустимая пара сдач.")

    def run(token: CancellationToken) -> SimilarityReport:
        token.checkpoint()
        a = extract_features(left, assignment)
        token.checkpoint()
        b = extract_features(right, assignment)
        token.checkpoint()
        pair = compare(a, b, method)
        token.checkpoint()
        return SimilarityReport(left.submission_id, method, ANALYZER_VERSION, pair)

    digest = config_hash(
        {
            "analyzer": method,
            "version": ANALYZER_VERSION,
            "assignment": asdict(assignment),
            "candidate": candidate.submission_hash,
        }
    )
    return PreparedAnalysis(record, method, digest, run)


def prepare_slow(
    record: StoredSubmission,
    mode: Literal["delay", "error", "hang"] = "delay",
    delay: float = 0.02,
) -> PreparedAnalysis:
    """Создать управляемый тестовый адаптер, в том числе без ответа."""
    if mode not in ("delay", "error", "hang") or not 0 <= delay < float("inf"):
        raise ValueError("Некорректные параметры тестового адаптера.")

    def run(token: CancellationToken) -> AnalysisReport:
        token.wait(None if mode == "hang" else delay)
        if mode == "error":
            raise RuntimeError("Тестовая ошибка адаптера.")
        return AnalysisReport(record.submission.submission_id, "slow", "1.0.0")

    return PreparedAnalysis(record, "slow", config_hash([mode, delay]), run)
