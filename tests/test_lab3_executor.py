"""Проверки ограничений и гонок с управляемыми событиями."""

from concurrent.futures import CancelledError
from dataclasses import replace
from threading import Barrier, Event, Lock

import pytest

from lab1.analysis_models import AnalysisReport
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository
from lab3.adapters import PreparedAnalysis, prepare_slow
from lab3.cancellation import CancellationToken
from lab3.errors import ExecutorClosedError, QueueFullError
from lab3.executor import JobExecutor
from lab3.models import JobStatus


def _record(raw):
    return SubmissionService(InMemorySubmissionRepository()).accept(raw).record


def _task(record, run):
    return PreparedAnalysis(record, "test", "config", run)


def _report(record):
    return AnalysisReport(record.submission.submission_id, "test", "1")


def test_twenty_jobs_limit_three(raw):
    record = _record(raw)
    barrier = Barrier(4, timeout=5)
    release = Event()
    lock = Lock()
    active = peak = started = 0

    def run(token):
        nonlocal active, peak, started
        with lock:
            active += 1
            started += 1
            peak = max(active, peak)
            first = started <= 3
        try:
            if first:
                barrier.wait()
            assert release.wait(5)
            token.checkpoint()
            return _report(record)
        finally:
            with lock:
                active -= 1

    with JobExecutor(3, 20) as executor:
        ids = [executor.submit(_task(record, run), 10) for _ in range(20)]
        try:
            barrier.wait()
            statuses = [executor.get(i).job.status for i in ids]
            assert statuses.count(JobStatus.RUNNING) == 3
            assert statuses.count(JobStatus.PENDING) == 17
        finally:
            release.set()
    assert peak == 3 and active == 0 and started == 20
    assert all(r.job.status == JobStatus.SUCCEEDED for r in executor.results())
    assert all(r.report is not None for r in executor.results())


def test_queue_full_pending_cancel_and_submission_preserved(raw):
    repository = InMemorySubmissionRepository()
    record = SubmissionService(repository).accept(raw).record
    entered, release = Event(), Event()
    calls = []

    def run(token):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return _report(record)

    with JobExecutor(1, 1) as executor:
        first = executor.submit(_task(record, run), 10)
        try:
            assert entered.wait(5)
            second = executor.submit(_task(record, run), 10)
            with pytest.raises(QueueFullError):
                executor.submit(_task(record, run))
            assert repository.get(record.submission.submission_id) == record
            assert len(executor.results()) == 2
            assert executor.cancel(second)
            assert not executor.cancel(second)
            result = executor.wait(second, 1)
            assert result.job.status == JobStatus.CANCELLED
            assert result.job.started_at is None
            assert result.report is None
        finally:
            release.set()
    assert executor.get(first).job.status == JobStatus.SUCCEEDED
    assert calls == [1]


def test_running_cancel_waits_for_actual_stop(raw):
    record = _record(raw)
    entered, acknowledged, release = Event(), Event(), Event()

    def run(token):
        entered.set()
        try:
            token.wait()
        except CancelledError:
            acknowledged.set()
            assert release.wait(5)
            raise

    with JobExecutor(1, 2) as executor:
        first = executor.submit(_task(record, run), 10)
        try:
            assert entered.wait(5)
            second = executor.submit(prepare_slow(record), 10)
            assert executor.cancel(first)
            assert acknowledged.wait(5)
            assert executor.get(first).job.status == JobStatus.RUNNING
            assert executor.get(second).job.status == JobStatus.PENDING
            with pytest.raises(TimeoutError):
                executor.wait(first, 0)
        finally:
            release.set()
    assert executor.get(first).job.status == JobStatus.CANCELLED
    assert executor.get(second).job.status == JobStatus.SUCCEEDED
    assert not executor.cancel(first)


def test_timeout_error_collect_and_no_report(raw):
    record = _record(raw)
    with JobExecutor(1, 5) as executor:
        timeout = executor.submit(prepare_slow(record, "hang"), 0.03)
        error = executor.submit(prepare_slow(record, "error", 0), 5)
        success = executor.submit(prepare_slow(record, "delay", 0), 5)
    assert executor.get(timeout).job.status == JobStatus.TIMED_OUT
    assert executor.get(timeout).job.error_code == "timeout"
    assert executor.get(error).job.status == JobStatus.FAILED
    assert executor.get(error).report is None
    assert executor.get(success).report is not None
    assert executor.get(success).job.status == JobStatus.SUCCEEDED


def test_context_exit_cancels_and_joins(raw):
    record = _record(raw)
    entered, stopped = Event(), Event()

    def run(token):
        entered.set()
        try:
            token.wait()
        finally:
            stopped.set()

    with pytest.raises(RuntimeError, match="exit"):
        with JobExecutor(1, 2) as executor:
            first = executor.submit(_task(record, run), 10)
            assert entered.wait(5)
            second = executor.submit(prepare_slow(record, "hang"), 10)
            raise RuntimeError("exit")
    assert stopped.is_set()
    assert executor.get(first).job.status == JobStatus.CANCELLED
    assert executor.get(second).job.status == JobStatus.CANCELLED
    executor.close()
    with pytest.raises(ExecutorClosedError):
        executor.submit(prepare_slow(record))


@pytest.mark.parametrize("limits", [(0, 1), (1, 0)])
def test_invalid_limits(limits):
    with pytest.raises(ValueError):
        JobExecutor(*limits)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_timeout(raw, timeout):
    with JobExecutor() as executor, pytest.raises(ValueError):
        executor.submit(prepare_slow(_record(raw)), timeout)


def test_metadata_error_and_snapshot(raw):
    record = _record(raw)
    with JobExecutor() as executor:
        job_id = executor.submit(
            _task(record, lambda _: replace(_report(record), analyzer_id="wrong"))
        )
        result = executor.wait(job_id, 5)
        assert result.job.status == JobStatus.FAILED
        assert result.report is None
        assert result.job.submission_hash == record.submission_hash
        assert result.job.config_hash == "config"
        assert result.job.attempt_no == 1
        assert result.job.created_at <= result.job.started_at <= result.job.finished_at


def test_token_deadline_and_cancel():
    token = CancellationToken(10)
    token.cancel()
    token.cancel()
    with pytest.raises(CancelledError):
        token.wait(0)


def test_worker_survives_adapter_system_exit(raw):
    record = _record(raw)

    def fail(token):
        raise SystemExit(1)

    with JobExecutor(1, 2) as executor:
        first = executor.submit(_task(record, fail))
        second = executor.submit(prepare_slow(record, delay=0))
    assert executor.get(first).job.status == JobStatus.FAILED
    assert executor.get(second).job.status == JobStatus.SUCCEEDED
