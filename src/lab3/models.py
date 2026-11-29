"""Снимки состояния задания и результаты исполнения."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from lab1.analysis_models import AnalysisReport
from lab2.models import PairReport


class JobStatus(StrEnum):
    """Терминальное состояние не изменяется повторным запросом отмены."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        """Проверить, завершено ли фактическое выполнение."""
        return self not in (JobStatus.PENDING, JobStatus.RUNNING)


@dataclass(frozen=True, slots=True)
class AnalysisJob:
    """Неизменяемый снимок одной попытки анализа принятой версии."""

    job_id: str
    submission_id: str
    submission_hash: str
    analyzer_id: str
    config_hash: str
    status: JobStatus
    attempt_no: int
    created_at: datetime
    timeout_seconds: float
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class SimilarityReport:
    """Отчёт одного задания сравнения с конкретной второй сдачей."""

    submission_id: str
    analyzer_id: str
    analyzer_version: str
    pair: PairReport


Report = AnalysisReport | SimilarityReport


@dataclass(frozen=True, slots=True)
class JobResult:
    """Состояние и отчёт читаются одним снимком, без промежуточного успеха."""

    job: AnalysisJob
    report: Report | None = None
