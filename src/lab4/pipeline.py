"""Восстанавливаемый последовательный CLI-конвейер поверх адаптеров ЛР-3."""

import random
import sqlite3
from collections.abc import Callable, Mapping
from concurrent.futures import CancelledError
from time import monotonic, sleep, time

from lab1.analysis import AnalysisError
from lab1.analysis_models import AnalysisReport
from lab1.errors import IntakeError
from lab3.cancellation import CancellationToken
from lab3.errors import JobTimedOut
from lab3.models import Report, SimilarityReport
from lab3.serialization import dump_report
from lab4.errors import ErrorCode, PermanentError, TransientError
from lab4.journal import Journal
from lab4.models import Job, Plan, Status
from lab4.plugins import Plugin, analyzer_version, build_plugins
from lab4.retry import RetryPolicy


def _no_crash(point: str) -> None:
    pass


class Pipeline:
    """Один владелец, один активный анализ; SQLite — источник истины."""

    def __init__(
        self,
        journal: Journal,
        *,
        plugins: Mapping[str, Plugin] | None = None,
        sample: Callable[[], float] = random.random,
        clock: Callable[[], float] = time,
        pause: Callable[[float], None] = sleep,
        crash: Callable[[str], None] = _no_crash,
    ) -> None:
        """Инъекция времени, случайности и аварии делает тесты управляемыми."""
        self.journal = journal
        self.plugins = build_plugins() if plugins is None else plugins
        self.sample, self.clock, self.pause, self.crash = sample, clock, pause, crash

    def run(self, run_id: str, plan: Plan | None = None) -> None:
        """Зарегистрировать план либо продолжить его из SQLite без исходных файлов."""
        with self.journal.database.execution_guard():
            if plan is not None:
                if plan.run_id != run_id:
                    raise ValueError("Несогласованный run_id.")
                self.journal.register(plan)
            policy = self.journal.policy(run_id)
            for initial in self.journal.jobs(run_id):
                self._process(initial, policy)

    def _retry_at(self, policy: RetryPolicy, attempt: int, now: float) -> float | None:
        if attempt >= policy.max_attempts:
            return None
        return now + policy.delay(attempt, self.sample())

    def _process(self, job: Job, policy: RetryPolicy) -> None:
        if job.status == Status.RUNNING:
            # Запись running пережила процесс. Бюджет попытки уже потрачен.
            now = self.clock()
            duration = max(0.0, now - self.journal.started_at(job)) * 1000
            self.journal.fail(
                job.job_id,
                ErrorCode.INTERRUPTED,
                now,
                duration,
                retry_at=self._retry_at(policy, job.attempt_no, now),
            )
        while True:
            job = self.journal.get(job.job_id)
            if job.status == Status.SUCCEEDED:
                if not job.acknowledged:
                    self.journal.acknowledge(job.job_id, self.clock())
                return
            if job.status.terminal:
                return
            if job.retry_at is not None:
                while (remaining := job.retry_at - self.clock()) > 0:
                    self.pause(remaining)
            self._attempt(job, policy)

    def _compute(self, job: Job, attempt: int) -> Report:
        spec = job.task.spec
        record = self.journal.submissions.get(spec.submission_id)
        plugin = self.plugins.get(spec.analyzer)
        if (
            record is None
            or plugin is None
            or job.task.analyzer_version != analyzer_version(spec.analyzer)
        ):
            raise PermanentError(ErrorCode.INVALID_CONFIGURATION)
        token = CancellationToken(spec.timeout)
        report = plugin.run(job.task, record, self.journal.submissions, attempt, token)
        token.checkpoint()
        if (
            not isinstance(report, (AnalysisReport, SimilarityReport))
            or report.submission_id != spec.submission_id
            or report.analyzer_id != spec.analyzer
            or report.analyzer_version != job.task.analyzer_version
        ):
            raise PermanentError(ErrorCode.INVALID_REPORT)
        try:
            dump_report(report)
        except (TypeError, ValueError) as exc:
            raise PermanentError(ErrorCode.INVALID_REPORT) from exc
        return report

    def _attempt(self, job: Job, policy: RetryPolicy) -> None:
        attempt = self.journal.start(job.job_id, self.clock())
        started = monotonic()
        code: ErrorCode
        retry = False
        status = Status.FAILED
        try:
            report = self._compute(job, attempt)
        except sqlite3.Error:
            raise
        except TransientError as exc:
            code = exc.code
            retry = True
        except PermanentError as exc:
            code = exc.code
        except JobTimedOut:
            code = ErrorCode.TIMEOUT
            status = Status.TIMED_OUT
        except CancelledError:
            code = ErrorCode.CANCELLED
            status = Status.CANCELLED
        except ValueError, IntakeError:
            code = ErrorCode.INVALID_CONFIGURATION
        except AnalysisError:
            code = ErrorCode.PLUGIN_ERROR
        except Exception:
            # Не выводить str(exc): plugin мог включить в него код или секрет.
            code = ErrorCode.PLUGIN_ERROR
        else:
            duration = (monotonic() - started) * 1000
            self.crash("before-save")
            # Ошибка хранилища не превращается в успех или отказ plugin.
            # При повторном запуске SQLite определит, был ли commit.
            self.journal.succeed(job.job_id, report, self.clock(), duration)
            self.crash("after-save")
            self.journal.acknowledge(job.job_id, self.clock())
            return
        now = self.clock()
        retry_at = self._retry_at(policy, attempt, now) if retry else None
        self.journal.fail(
            job.job_id,
            code,
            now,
            (monotonic() - started) * 1000,
            retry_at=retry_at,
            status=status,
        )
