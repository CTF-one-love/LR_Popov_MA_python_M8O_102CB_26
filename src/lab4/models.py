"""Неизменяемый план конвейера и снимок логического задания."""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite

from lab1.analysis_models import Assignment
from lab1.models import StoredSubmission
from lab4.retry import RetryPolicy


class Status(StrEnum):
    """Состояния логического задания; retry_wait не является финальным."""

    PENDING = "pending"
    RUNNING = "running"
    RETRY_WAIT = "retry_wait"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        """Не возобновлять завершённые задания."""
        return self in (self.SUCCEEDED, self.FAILED, self.TIMED_OUT, self.CANCELLED)


@dataclass(frozen=True, slots=True)
class JobSpec:
    """Снимок входных настроек; при восстановлении файлы не нужны."""

    submission_id: str
    analyzer: str = "length"
    against: str | None = None
    mode: str = "transient"
    fail_attempts: int = 1
    timeout: float = 5.0

    def __post_init__(self) -> None:
        """Проверить конфигурацию до записи плана."""
        if not isinstance(self.submission_id, str) or not self.submission_id.strip():
            raise ValueError("Требуется submission_id.")
        if self.analyzer not in (
            "length",
            "template",
            "ai-declaration",
            "token",
            "ast",
            "fault",
            "word-count",
        ):
            raise ValueError("Неизвестный анализатор.")
        if self.mode not in ("transient", "permanent", "unavailable", "timeout", "ok"):
            raise ValueError("Неизвестный режим тестового plugin.")
        if type(self.fail_attempts) is not int or not 0 <= self.fail_attempts <= 20:
            raise ValueError("fail_attempts: целое число от 0 до 20.")
        if (
            type(self.timeout) not in (int, float)
            or not isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError("Тайм-аут должен быть положительным и конечным.")
        if self.analyzer in ("token", "ast"):
            if not isinstance(self.against, str) or not self.against.strip():
                raise ValueError("Требуется against.")
        elif self.against is not None:
            raise ValueError("against применим только к token/ast.")


@dataclass(frozen=True, slots=True)
class PlannedTask:
    """Входные данные и версия анализатора, фиксируемые до запуска."""

    spec: JobSpec
    assignment: Assignment | None
    analyzer_version: str


@dataclass(frozen=True, slots=True)
class Plan:
    """План регистрируется атомарно целиком."""

    run_id: str
    policy: RetryPolicy
    records: tuple[StoredSubmission, ...]
    tasks: tuple[PlannedTask, ...]
    intake_errors: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Job:
    """Снимок задания, независимо от количества его попыток."""

    job_id: str
    correlation_id: str
    task: PlannedTask
    status: Status
    attempt_no: int
    retry_at: float | None
    error_code: str | None
    acknowledged: bool
