"""Ограниченный исполнитель: очередь, состояния и жизненный цикл потоков."""

from asyncio import CancelledError as AsyncCancelledError
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from math import isfinite
from queue import Queue
from threading import Condition, Lock
from types import TracebackType
from typing import Self
from uuid import uuid4

from lab3.adapters import PreparedAnalysis
from lab3.cancellation import CancellationToken
from lab3.errors import ExecutorClosedError, JobTimedOut, QueueFullError
from lab3.models import AnalysisJob, JobResult, JobStatus, Report
from lab3.repository import (
    IdempotencyConflictError,
    InMemoryJobRepository,
    JobRepository,
)


class JobExecutor:
    """Фиксированные worker-циклы не создают скрытую очередь futures на каждый job."""

    def __init__(
        self,
        concurrency_limit: int = 3,
        queue_limit: int = 20,
        *,
        repository: JobRepository | None = None,
    ) -> None:
        """Запустить ограниченное число рабочих потоков и очередь ожидания."""
        if concurrency_limit < 1 or queue_limit < 1:
            raise ValueError("Лимиты должны быть положительными.")
        self._queue: Queue[tuple[str, PreparedAnalysis] | None] = Queue(queue_limit)
        self._condition = Condition()
        self._close_lock = Lock()
        self._repository = (
            repository if repository is not None else InMemoryJobRepository()
        )
        self._owned: set[str] = set()
        self._storage_errors: dict[str, Exception] = {}
        self._tokens: dict[str, CancellationToken] = {}
        self._closed = False
        self._pool = ThreadPoolExecutor(
            max_workers=concurrency_limit, thread_name_prefix="lab3-worker"
        )
        self._workers = [
            self._pool.submit(self._worker) for _ in range(concurrency_limit)
        ]

    def submit(
        self,
        task: PreparedAnalysis,
        timeout_seconds: float = 5.0,
        *,
        idempotency_key: str | None = None,
    ) -> str:
        """Поставить принятую сдачу без ожидания свободного места в очереди."""
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Тайм-аут должен быть положительным и конечным.")
        with self._condition:
            if self._closed:
                raise ExecutorClosedError("Исполнитель закрыт.")
            if idempotency_key is not None:
                if not idempotency_key.strip():
                    raise ValueError("Пустой idempotency_key.")
                existing = self._repository.find_key(idempotency_key)
                if existing is not None:
                    job = existing.job
                    if (job.submission_hash, job.analyzer_id, job.config_hash) != (
                        task.record.submission_hash,
                        task.analyzer_id,
                        task.config_hash,
                    ):
                        raise IdempotencyConflictError(
                            "Ключ использован для другой нагрузки."
                        )
                    return job.job_id
            if self._queue.full():
                raise QueueFullError("Очередь заданий заполнена.")
            key = uuid4().hex
            attempt = 1
            if idempotency_key is not None:
                attempt += max(
                    (
                        r.job.attempt_no
                        for r in self._repository.all()
                        if r.job.submission_hash == task.record.submission_hash
                        and r.job.analyzer_id == task.analyzer_id
                    ),
                    default=0,
                )
            job = AnalysisJob(
                key,
                task.record.submission.submission_id,
                task.record.submission_hash,
                task.analyzer_id,
                task.config_hash,
                JobStatus.PENDING,
                attempt,
                datetime.now(UTC),
                timeout_seconds,
                idempotency_key=idempotency_key,
            )
            # Сначала сохранить pending. Worker читает состояние под Condition.
            self._repository.add(JobResult(job))
            self._owned.add(key)
            self._queue.put_nowait((key, task))
            return key

    def get(self, job_id: str) -> JobResult:
        """Прочитать согласованный снимок состояния и результата."""
        with self._condition:
            return self._repository.get(job_id)

    def results(self) -> tuple[JobResult, ...]:
        """Получить все принятые задания в порядке постановки."""
        with self._condition:
            return self._repository.all()

    def wait(self, job_id: str, timeout: float | None = None) -> JobResult:
        """Ожидать терминальное состояние; тайм-аут ожидания не отменяет job."""
        with self._condition:
            if not self._condition.wait_for(
                lambda: (
                    job_id in self._storage_errors
                    or self._repository.get(job_id).job.status.terminal
                ),
                timeout,
            ):
                raise TimeoutError("Задание ещё выполняется.")
            if job_id in self._storage_errors:
                raise RuntimeError("Ошибка хранения задания.") from (
                    self._storage_errors[job_id]
                )
            return self._repository.get(job_id)

    def cancel(self, job_id: str) -> bool:
        """Запросить отмену; слот running не освобождается до выхода адаптера."""
        with self._condition:
            job = self._repository.get(job_id).job
            if job.status.terminal or job_id not in self._owned:
                return False
            if job.status == JobStatus.PENDING:
                self._finish(job, JobStatus.CANCELLED, None)
            else:
                if job_id not in self._tokens:
                    return False
                self._tokens[job_id].cancel()
            return True

    def _finish(
        self, job: AnalysisJob, status: JobStatus, report: Report | None
    ) -> None:
        # Вызывается под общей блокировкой: succeeded и отчёт публикуются вместе.
        messages = {
            JobStatus.FAILED: ("analyzer_error", "Не удалось выполнить анализ."),
            JobStatus.CANCELLED: ("cancelled", "Задание отменено."),
            JobStatus.TIMED_OUT: ("timeout", "Истёк тайм-аут выполнения."),
        }
        code, message = messages.get(status, (None, None))
        updated = replace(
            job,
            status=status,
            finished_at=datetime.now(UTC),
            error_code=code,
            error_message=message,
        )
        self._repository.save(JobResult(updated, report))
        self._condition.notify_all()

    def _execute(self, job_id: str, task: PreparedAnalysis) -> None:
        with self._condition:
            job = self._repository.get(job_id).job
            if job.status.terminal:
                return
            job = replace(job, status=JobStatus.RUNNING, started_at=datetime.now(UTC))
            token = CancellationToken(job.timeout_seconds)
            self._tokens[job_id] = token
            self._repository.save(JobResult(job))
        report: Report | None = None
        status = JobStatus.SUCCEEDED
        try:
            token.checkpoint()
            report = task.run(token)
            if (
                report.submission_id != job.submission_id
                or report.analyzer_id != job.analyzer_id
                or not report.analyzer_version.strip()
            ):
                raise ValueError("Некорректный отчёт.")
        except CancelledError, AsyncCancelledError:
            status = JobStatus.CANCELLED
        except JobTimedOut:
            status = JobStatus.TIMED_OUT
        except BaseException:
            # Граница рабочего потока: даже SystemExit адаптера не теряет worker.
            # Содержимое исключения может включать данные сдачи.
            status = JobStatus.FAILED
        with self._condition:
            # Разрешить гонку отмены и завершения до публикации результата.
            try:
                token.checkpoint()
            except CancelledError:
                status = JobStatus.CANCELLED
            except JobTimedOut:
                status = JobStatus.TIMED_OUT
            self._finish(job, status, report if status == JobStatus.SUCCEEDED else None)
            del self._tokens[job_id]

    def _worker(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                try:
                    self._execute(*item)
                except Exception as exc:
                    # Сбой БД не должен убить worker и заблокировать queue.join().
                    with self._condition:
                        job_id = item[0]
                        self._tokens.pop(job_id, None)
                        self._storage_errors[job_id] = exc
                        self._condition.notify_all()
            finally:
                self._queue.task_done()

    def close(self, *, cancel: bool = False) -> None:
        """Запретить постановку, дождаться задач и завершить все рабочие потоки."""
        with self._close_lock:
            with self._condition:
                if self._closed:
                    return
                self._closed = True
                if cancel:
                    for job_id in self._owned:
                        if job_id not in self._storage_errors:
                            try:
                                self.cancel(job_id)
                            except Exception as exc:
                                self._storage_errors[job_id] = exc
                                if job_id in self._tokens:
                                    self._tokens[job_id].cancel()
            self._queue.join()
            for _ in self._workers:
                self._queue.put(None)
            self._pool.shutdown(wait=True)
            for worker in self._workers:
                worker.result()
            if self._storage_errors:
                raise RuntimeError("Ошибка хранения задания.") from next(
                    iter(self._storage_errors.values())
                )

    def __enter__(self) -> Self:
        """Передать исполнитель в контекстный менеджер."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """При исключении запросить остановку, затем дождаться выхода потоков."""
        self.close(cancel=exc_type is not None)
