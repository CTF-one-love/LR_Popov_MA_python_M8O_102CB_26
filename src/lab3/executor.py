"""Ограниченный исполнитель: очередь, состояния и жизненный цикл потоков."""

from asyncio import CancelledError as AsyncCancelledError
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from math import isfinite
from queue import Full, Queue
from threading import Condition, Lock
from types import TracebackType
from typing import Self
from uuid import uuid4

from lab3.adapters import PreparedAnalysis
from lab3.cancellation import CancellationToken
from lab3.errors import ExecutorClosedError, JobTimedOut, QueueFullError
from lab3.models import AnalysisJob, JobResult, JobStatus, Report
from lab3.repository import InMemoryJobRepository


class JobExecutor:
    """Фиксированные worker-циклы не создают скрытую очередь futures на каждый job."""

    def __init__(self, concurrency_limit: int = 3, queue_limit: int = 20) -> None:
        """Запустить ограниченное число рабочих потоков и очередь ожидания."""
        if concurrency_limit < 1 or queue_limit < 1:
            raise ValueError("Лимиты должны быть положительными.")
        self._queue: Queue[tuple[str, PreparedAnalysis] | None] = Queue(queue_limit)
        self._condition = Condition()
        self._close_lock = Lock()
        self._repository = InMemoryJobRepository()
        self._tokens: dict[str, CancellationToken] = {}
        self._closed = False
        self._pool = ThreadPoolExecutor(
            max_workers=concurrency_limit, thread_name_prefix="lab3-worker"
        )
        self._workers = [
            self._pool.submit(self._worker) for _ in range(concurrency_limit)
        ]

    def submit(self, task: PreparedAnalysis, timeout_seconds: float = 5.0) -> str:
        """Поставить принятую сдачу без ожидания свободного места в очереди."""
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Тайм-аут должен быть положительным и конечным.")
        with self._condition:
            if self._closed:
                raise ExecutorClosedError("Исполнитель закрыт.")
            key = uuid4().hex
            job = AnalysisJob(
                key,
                task.record.submission.submission_id,
                task.record.submission_hash,
                task.analyzer_id,
                task.config_hash,
                JobStatus.PENDING,
                1,
                datetime.now(UTC),
                timeout_seconds,
            )
            try:
                self._queue.put_nowait((key, task))
            except Full as exc:
                # Сдача уже принята ЛР-1; отказ касается только запуска анализа.
                raise QueueFullError("Очередь заданий заполнена.") from exc
            self._repository.add(JobResult(job))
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
                lambda: self._repository.get(job_id).job.status.terminal, timeout
            ):
                raise TimeoutError("Задание ещё выполняется.")
            return self._repository.get(job_id)

    def cancel(self, job_id: str) -> bool:
        """Запросить отмену; слот running не освобождается до выхода адаптера."""
        with self._condition:
            job = self._repository.get(job_id).job
            if job.status.terminal:
                return False
            if job.status == JobStatus.PENDING:
                self._finish(job, JobStatus.CANCELLED, None)
            else:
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
                self._execute(*item)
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
                    for result in self._repository.all():
                        self.cancel(result.job.job_id)
            self._queue.join()
            for _ in self._workers:
                self._queue.put(None)
            self._pool.shutdown(wait=True)
            for worker in self._workers:
                worker.result()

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
