"""Контракт хранения заданий и реализация в памяти."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol

from lab3.models import AnalysisJob, JobResult, JobStatus


class IdempotencyConflictError(ValueError):
    """Ключ уже использован для другой нагрузки."""


class JobRepository(Protocol):
    """Состояние и отчёт сохраняются одним согласованным снимком."""

    def add(self, result: JobResult) -> None:
        """Создать задание без замены существующего."""
        ...

    def get(self, job_id: str) -> JobResult:
        """Прочитать снимок или поднять KeyError."""
        ...

    def save(self, result: JobResult) -> None:
        """Сохранить допустимый переход состояния."""
        ...

    def all(self) -> tuple[JobResult, ...]:
        """Вернуть историю в порядке создания."""
        ...

    def find_key(self, key: str) -> JobResult | None:
        """Найти ранее принятый ключ."""
        ...

    def recover(self) -> int:
        """Завершить прерванные попытки при исключительном владении исполнителем."""
        ...


def validate_result(result: JobResult) -> None:
    """Не допустить готового статуса без отчёта или чужого результата."""
    job, report = result.job, result.report
    if (job.status == JobStatus.SUCCEEDED) != (report is not None):
        raise ValueError("Статус и отчёт не согласованы.")
    if report is not None and (
        report.submission_id != job.submission_id
        or report.analyzer_id != job.analyzer_id
        or not report.analyzer_version.strip()
    ):
        raise ValueError("Отчёт не соответствует заданию.")


def validate_transition(old: JobResult, new: JobResult) -> None:
    """Защитить неизменяемые поля, историю и терминальные состояния."""
    validate_result(new)
    if old == new:
        return
    a, b = old.job, new.job
    if (
        replace(
            a,
            status=b.status,
            started_at=b.started_at,
            finished_at=b.finished_at,
            error_code=b.error_code,
            error_message=b.error_message,
        )
        != b
    ):
        raise ValueError("Изменены неизменяемые поля задания.")
    allowed = {
        JobStatus.PENDING: {JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.FAILED},
        JobStatus.RUNNING: {
            JobStatus.SUCCEEDED,
            JobStatus.FAILED,
            JobStatus.TIMED_OUT,
            JobStatus.CANCELLED,
        },
    }
    if b.status not in allowed.get(a.status, set()):
        raise ValueError("Недопустимый переход состояния.")


def interrupted(job: AnalysisJob) -> JobResult:
    """Зафиксировать прерывание без автоматического повтора анализа."""
    return JobResult(
        replace(
            job,
            status=JobStatus.FAILED,
            finished_at=datetime.now(UTC),
            error_code="interrupted",
            error_message="Предыдущий запуск прерван.",
        )
    )


class InMemoryJobRepository:
    """Доступ синхронизируется владельцем, JobExecutor."""

    def __init__(self) -> None:
        """Создать независимое хранилище."""
        self._items: dict[str, JobResult] = {}

    def add(self, result: JobResult) -> None:
        """Не заменять ранее созданное задание."""
        validate_result(result)
        job = result.job
        if job.job_id in self._items:
            raise ValueError("Повтор идентификатора задания.")
        if job.idempotency_key is not None and self.find_key(job.idempotency_key):
            raise IdempotencyConflictError("Ключ уже существует.")
        self._items[job.job_id] = result

    def get(self, job_id: str) -> JobResult:
        """Вернуть неизменяемый снимок состояния."""
        return self._items[job_id]

    def save(self, result: JobResult) -> None:
        """Сохранить состояние вместе с отчётом."""
        key = result.job.job_id
        validate_transition(self.get(key), result)
        self._items[key] = result

    def all(self) -> tuple[JobResult, ...]:
        """Вернуть снимки в порядке постановки."""
        return tuple(self._items.values())

    def find_key(self, key: str) -> JobResult | None:
        """Найти ранее созданное задание по ключу."""
        return next((r for r in self.all() if r.job.idempotency_key == key), None)

    def recover(self) -> int:
        """Пометить незавершённые задания прерванными."""
        pending = [r.job for r in self.all() if not r.job.status.terminal]
        for job in pending:
            self.save(interrupted(job))
        return len(pending)
