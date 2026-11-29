"""Явное JSON-представление моделей; без pickle и исполнения данных."""

import json
from dataclasses import asdict
from datetime import datetime

from lab1.analysis_models import AnalysisReport, Evidence, RubricFeedback, Similarity
from lab1.hashing import submission_hash
from lab1.models import StoredSubmission
from lab1.validation import validate_submission
from lab2.models import LineRange, MatchEvidence, PairReport, TemplateInfo
from lab3.models import AnalysisJob, JobStatus, Report, SimilarityReport


def dump_submission(record: StoredSubmission) -> str:
    """Сохранить исходную сдачу без изменения текста и кода."""
    payload = asdict(record.submission)
    payload["timestamp"] = record.submission.timestamp.isoformat()
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def load_submission(payload: str, digest: str) -> StoredSubmission:
    """Восстановить сдачу с проверкой её отпечатка."""
    submission = validate_submission(json.loads(payload))
    if submission_hash(submission) != digest:
        raise ValueError("Хеш сохранённой сдачи не совпадает.")
    return StoredSubmission(submission, digest)


def dump_job(job: AnalysisJob) -> str:
    """Сериализовать снимок задания с датами ISO 8601."""
    return json.dumps(asdict(job), default=str, ensure_ascii=False, allow_nan=False)


def load_job(payload: str) -> AnalysisJob:
    """Восстановить типы дат и статуса."""
    data = json.loads(payload)
    for field in ("created_at", "started_at", "finished_at"):
        if data[field] is not None:
            data[field] = datetime.fromisoformat(data[field])
    data["status"] = JobStatus(data["status"])
    return AnalysisJob(**data)


def dump_report(report: Report) -> str:
    """Сохранить тип отчёта и все его вложенные данные."""
    kind = "similarity" if isinstance(report, SimilarityReport) else "analysis"
    return json.dumps(
        {"kind": kind, "data": asdict(report)},
        ensure_ascii=False,
        allow_nan=False,
    )


def load_report(payload: str) -> Report:
    """Восстановить обе разновидности отчётов с неизменяемыми кортежами."""
    obj = json.loads(payload)
    data = obj["data"]
    if obj["kind"] == "analysis":
        data["rubric_feedback"] = tuple(
            RubricFeedback(**x) for x in data["rubric_feedback"]
        )
        data["evidence"] = tuple(Evidence(**x) for x in data["evidence"])
        if data["similarity"] is not None:
            data["similarity"] = Similarity(**data["similarity"])
        return AnalysisReport(**data)
    if obj["kind"] != "similarity":
        raise ValueError("Неизвестный тип отчёта.")
    pair = data["pair"]
    pair["evidence"] = tuple(
        MatchEvidence(
            tuple(LineRange(**x) for x in item["left"]),
            tuple(LineRange(**x) for x in item["right"]),
        )
        for item in pair["evidence"]
    )
    for name in ("left_template", "right_template"):
        template = pair[name]
        pair[name] = TemplateInfo(
            tuple(template["matched_lines"]),
            tuple(template["ast_excluded_lines"]),
        )
    data["pair"] = PairReport(**pair)
    return SimilarityReport(**data)
