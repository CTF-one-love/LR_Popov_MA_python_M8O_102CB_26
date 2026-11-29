"""Контракт репозиториев, транзакции и независимые процессы CLI."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from threading import Event

import pytest

from lab1.analysis_models import Assignment, Context
from lab1.errors import SubmissionConflictError
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository
from lab3.adapters import prepare_lab1, prepare_similarity, prepare_slow
from lab3.cancellation import CancellationToken
from lab3.executor import JobExecutor
from lab3.models import JobResult, JobStatus
from lab3.repository import IdempotencyConflictError, InMemoryJobRepository
from lab3.sqlite_repository import (
    SQLiteDatabase,
    SQLiteJobRepository,
    SQLiteSubmissionRepository,
)


@pytest.fixture(params=["memory", "sqlite"])
def repositories(request, tmp_path):
    if request.param == "memory":
        return InMemorySubmissionRepository(), InMemoryJobRepository()
    db = SQLiteDatabase(tmp_path / "test.db")
    return SQLiteSubmissionRepository(db), SQLiteJobRepository(db)


def test_submission_contract(repositories, raw):
    submissions, _ = repositories
    service = SubmissionService(submissions)
    original = service.accept(raw).record
    assert service.accept(raw).record == original
    with pytest.raises(SubmissionConflictError):
        service.accept(dict(raw, text="changed"))
    assert submissions.get(raw["submission_id"]) == original
    assert submissions.get("missing") is None
    with pytest.raises(SubmissionConflictError):
        submissions.add(original)


def test_job_contract(repositories, raw):
    submissions, jobs = repositories
    record = SubmissionService(submissions).accept(raw).record
    task = prepare_slow(record, "error", 0)
    with JobExecutor(repository=jobs) as executor:
        first = executor.submit(task, idempotency_key="first")
        assert executor.submit(task, idempotency_key="first") == first
        assert executor.wait(first, 5).job.status == JobStatus.FAILED
        with pytest.raises(IdempotencyConflictError):
            executor.submit(prepare_slow(record), idempotency_key="first")
        second = executor.submit(task, idempotency_key="second")
        assert executor.wait(second, 5).job.attempt_no == 2
        third = executor.submit(prepare_slow(record, delay=0), idempotency_key="third")
        assert executor.wait(third, 5).job.status == JobStatus.SUCCEEDED
        with pytest.raises(ValueError):
            executor.submit(task, idempotency_key=" ")
    assert [r.job.job_id for r in jobs.all()] == [first, second, third]
    result = jobs.get(third)
    assert result.report is not None and result.job.attempt_no == 3
    assert jobs.find_key("third") == result
    assert jobs.find_key("missing") is None
    with pytest.raises(KeyError):
        jobs.get("missing")
    with pytest.raises(ValueError):
        jobs.save(JobResult(result.job))
    with pytest.raises(ValueError):
        jobs.save(JobResult(replace(result.job, status=JobStatus.RUNNING)))
    with pytest.raises(ValueError):
        jobs.add(result)
    with pytest.raises(IdempotencyConflictError):
        jobs.add(replace(result, job=replace(result.job, job_id="new")))
    assert jobs.recover() == 0


def test_recovery_contract(repositories, raw):
    submissions, jobs = repositories
    record = SubmissionService(submissions).accept(raw).record
    with JobExecutor(repository=jobs) as executor:
        key = executor.submit(prepare_slow(record, delay=0), idempotency_key="old")
    original = jobs.get(key)
    for name, state in [("p", JobStatus.PENDING), ("r", JobStatus.RUNNING)]:
        job = replace(
            original.job,
            job_id=name,
            idempotency_key=name,
            status=state,
            started_at=None if name == "p" else datetime.now(UTC),
            finished_at=None,
        )
        jobs.add(JobResult(job))
    assert jobs.recover() == 2
    for name in ("p", "r"):
        result = jobs.get(name)
        assert result.job.status == JobStatus.FAILED
        assert result.job.error_code == "interrupted" and result.report is None
    assert jobs.get(key) == original and jobs.recover() == 0


def test_cancel_persisted(repositories, raw):
    submissions, jobs = repositories
    record = SubmissionService(submissions).accept(raw).record
    entered = Event()
    task = prepare_slow(record, "hang")

    def run(token):
        entered.set()
        return task.run(token)

    with JobExecutor(repository=jobs) as executor:
        key = executor.submit(replace(task, run=run), 10, idempotency_key="cancel")
        assert entered.wait(5)
        assert executor.cancel(key)
        assert executor.wait(key, 5).job.status == JobStatus.CANCELLED
    assert jobs.get(key).report is None


def test_sqlite_rollback_and_worker_survives(tmp_path, raw):
    db = SQLiteDatabase(tmp_path / "test.db")
    submissions = SQLiteSubmissionRepository(db)
    jobs = SQLiteJobRepository(db)
    record = SubmissionService(submissions).accept(raw).record
    with db.transaction(write=True) as connection:
        connection.execute(
            """CREATE TRIGGER reject_report BEFORE INSERT ON analysis_reports
            BEGIN SELECT RAISE(ABORT, 'injected error'); END"""
        )
    with pytest.raises(RuntimeError, match="Ошибка хранения"):
        with JobExecutor(1, 3, repository=jobs) as executor:
            failed = executor.submit(
                prepare_slow(record, delay=0), idempotency_key="fail"
            )
            later = executor.submit(
                prepare_slow(record, "error", 0), idempotency_key="next"
            )
            assert executor.wait(later, 5).job.status == JobStatus.FAILED
            with pytest.raises(RuntimeError):
                executor.wait(failed, 5)
    reopened = SQLiteJobRepository(SQLiteDatabase(db.path))
    assert reopened.get(failed).job.status == JobStatus.RUNNING
    assert reopened.get(failed).report is None
    with db.transaction() as connection:
        count = connection.execute("SELECT count(*) FROM analysis_reports").fetchone()
        assert count[0] == 0
    assert reopened.recover() == 1
    assert reopened.get(failed).job.error_code == "interrupted"


def test_roundtrip_reports(tmp_path, raw):
    db = SQLiteDatabase(tmp_path / "test.db")
    submissions = SQLiteSubmissionRepository(db)
    service = SubmissionService(submissions)
    a = service.accept(raw).record
    b = service.accept(dict(raw, submission_id="second", student_id="other")).record
    assignment = Assignment(raw["assignment_id"], "test", ("print('demo')",))
    jobs = SQLiteJobRepository(db)
    tasks = [
        prepare_lab1(a, Context(assignment, submissions), name)
        for name in ("length", "template", "ai-declaration")
    ]
    tasks += [
        prepare_similarity(a, b, replace(assignment, allowed_template_lines=()), method)
        for method in ("token", "ast")
    ]
    expected = [task.run(CancellationToken(5)) for task in tasks]
    with JobExecutor(repository=jobs) as executor:
        ids = [
            executor.submit(task, idempotency_key=str(i))
            for i, task in enumerate(tasks)
        ]
    other = SQLiteJobRepository(SQLiteDatabase(db.path))
    assert [other.get(key).report for key in ids] == expected
    reopened_submissions = SQLiteSubmissionRepository(SQLiteDatabase(db.path))
    assert reopened_submissions.get(a.submission.submission_id) == a


def test_cli_processes(tmp_path, raw):
    source = tmp_path / "submission.json"
    source.write_text(json.dumps(raw), encoding="utf-8")
    db = tmp_path / "state.sqlite3"
    env = dict(os.environ, PYTHONIOENCODING="utf-8")

    def cli(*args, code=0):
        result = subprocess.run(
            [sys.executable, "-m", "lab3", *args, "--db", str(db), "--format", "json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=15,
        )
        assert result.returncode == code, result.stderr + result.stdout
        return json.loads(result.stdout)

    assert cli("submit", str(source))["status"] == "accepted"
    assert cli("submit", str(source))["status"] == "duplicate"
    args = ("analyze", raw["submission_id"], "--idempotency-key", "first")
    job = cli(*args)
    assert cli(*args) == job
    key = job["job_id"]
    assert cli("status", key) == job
    assert cli("report", key)["analyzer_id"] == "length"
    assert cli(*args, "--analyzer", "template", code=2)["error"] == "conflict"
    bad = cli(
        "analyze",
        raw["submission_id"],
        "--idempotency-key",
        "bad",
        "--analyzer",
        "slow",
        "--mode",
        "error",
        code=1,
    )
    assert cli("report", bad["job_id"], code=1)["error"] == "report_not_ready"
    assert len(cli("history")) == 2
    assert cli("recover")["recovered"] == 0
    assert cli("status", "missing", code=2)["error"] == "not_found"
    assert (
        cli("analyze", "missing", "--idempotency-key", "x", code=2)["error"]
        == "not_found"
    )
    assert (
        cli("submit", str(tmp_path / "missing"), code=2)["error"] == "operation_failed"
    )


def test_execution_guard_does_not_recover_live_job(tmp_path, raw):
    from lab3.cli import main

    db = SQLiteDatabase(tmp_path / "db.sqlite3")
    submissions = SQLiteSubmissionRepository(db)
    jobs = SQLiteJobRepository(db)
    record = SubmissionService(submissions).accept(raw).record
    with db.execution_guard(), JobExecutor(repository=jobs) as executor:
        key = executor.submit(prepare_slow(record, "hang"), 10, idempotency_key="live")
        assert main(["status", key, "--db", str(db.path)]) == 0
        assert not jobs.get(key).job.status.terminal
        assert main(["recover", "--db", str(db.path)]) == 2
        executor.cancel(key)
    assert jobs.get(key).job.status == JobStatus.CANCELLED


def test_cli_in_process_and_recovery(tmp_path, raw, capsys):
    from lab3.cli import main

    db = tmp_path / "db.sqlite3"
    source = tmp_path / "submission.json"
    source.write_text(json.dumps(raw), encoding="utf-8")

    def cli(*args, code=0):
        assert main([*args, "--db", str(db), "--format", "json"]) == code
        return json.loads(capsys.readouterr().out)

    assert cli("submit", str(source))["status"] == "accepted"
    result = cli("analyze", raw["submission_id"], "--idempotency-key", "a")
    assert cli("status", result["job_id"]) == result
    assert cli("report", result["job_id"])["analyzer_id"] == "length"
    assert cli("analyze", raw["submission_id"], "--idempotency-key", "a") == result
    assert (
        cli(
            "analyze",
            raw["submission_id"],
            "--idempotency-key",
            "a",
            "--timeout",
            "10",
            code=2,
        )["error"]
        == "conflict"
    )
    failed = cli(
        "analyze",
        raw["submission_id"],
        "--idempotency-key",
        "b",
        "--analyzer",
        "slow",
        "--mode",
        "error",
        code=1,
    )
    assert cli("report", failed["job_id"], code=1)["error"] == "report_not_ready"
    assert len(cli("history", "--submission-id", raw["submission_id"])) == 2
    assert cli("history", "--submission-id", "missing") == []
    jobs = SQLiteJobRepository(SQLiteDatabase(db))
    old = jobs.get(result["job_id"]).job
    jobs.add(
        JobResult(
            replace(
                old,
                job_id="stale",
                idempotency_key="stale",
                status=JobStatus.RUNNING,
                finished_at=None,
            )
        )
    )
    assert cli("status", "stale")["error_code"] == "interrupted"
    assert cli("recover")["recovered"] == 0
    assert cli("status", "missing", code=2)["error"] == "not_found"
    assert (
        cli("submit", str(tmp_path / "missing"), code=2)["error"] == "operation_failed"
    )
    assert (
        cli("analyze", "missing", "--idempotency-key", "x", code=2)["error"]
        == "not_found"
    )
    assert (
        cli(
            "analyze",
            raw["submission_id"],
            "--idempotency-key",
            "x",
            "--analyzer",
            "ast",
            code=2,
        )["error"]
        == "operation_failed"
    )
    source.write_text(
        json.dumps(dict(raw, submission_id="second", student_id="other")),
        encoding="utf-8",
    )
    cli("submit", str(source))
    pair = cli(
        "analyze",
        raw["submission_id"],
        "--idempotency-key",
        "pair",
        "--analyzer",
        "ast",
        "--against",
        "second",
    )
    assert cli("report", pair["job_id"])["pair"]["method"] == "ast"
    assert main(["report", pair["job_id"], "--db", str(db)]) == 0
    assert "ast" in capsys.readouterr().out


def test_contract_rejects_changed_metadata(repositories, raw):
    submissions, jobs = repositories
    record = SubmissionService(submissions).accept(raw).record
    with JobExecutor(repository=jobs) as executor:
        key = executor.submit(prepare_slow(record, delay=0))
    result = jobs.get(key)
    with pytest.raises(ValueError):
        jobs.save(replace(result, job=replace(result.job, config_hash="changed")))
    with pytest.raises(ValueError):
        jobs.add(replace(result, job=replace(result.job, analyzer_id="wrong")))


def test_persistent_queue_limit_twenty(repositories, raw):
    from threading import Barrier, Lock

    from lab3.errors import QueueFullError

    submissions, jobs = repositories
    record = SubmissionService(submissions).accept(raw).record
    task = prepare_slow(record, delay=0)
    barrier = Barrier(4, timeout=10)
    release, lock = Event(), Lock()
    active = peak = starts = 0

    def run(token):
        nonlocal active, peak, starts
        with lock:
            active += 1
            starts += 1
            first = starts <= 3
            peak = max(peak, active)
        try:
            if first:
                barrier.wait()
            assert release.wait(10)
            return task.run(token)
        finally:
            with lock:
                active -= 1

    prepared = replace(task, run=run)
    with JobExecutor(3, 17, repository=jobs) as executor:
        ids = [executor.submit(prepared, 20, idempotency_key=str(i)) for i in range(3)]
        try:
            barrier.wait()
            ids.extend(
                executor.submit(prepared, 20, idempotency_key=str(i))
                for i in range(3, 20)
            )
            assert executor.submit(prepared, 20, idempotency_key="0") == ids[0]
            with pytest.raises(QueueFullError):
                executor.submit(prepared, 20, idempotency_key="overflow")
            statuses = [executor.get(i).job.status for i in ids]
            assert statuses.count(JobStatus.RUNNING) == 3
            assert statuses.count(JobStatus.PENDING) == 17
            assert submissions.get(record.submission.submission_id) == record
        finally:
            release.set()
    assert peak == 3 and starts == 20 and active == 0
    assert len(jobs.all()) == 20
    assert all(r.job.status == JobStatus.SUCCEEDED and r.report for r in jobs.all())


def test_storage_failure_during_close(raw):
    class BrokenRepository(InMemoryJobRepository):
        def save(self, result):
            if result.job.status == JobStatus.CANCELLED:
                raise OSError("injected storage failure")
            super().save(result)

    repository = BrokenRepository()
    record = SubmissionService(InMemorySubmissionRepository()).accept(raw).record
    entered = Event()
    task = prepare_slow(record, "hang")

    def run(token):
        entered.set()
        return task.run(token)

    executor = JobExecutor(1, 2, repository=repository)
    executor.submit(replace(task, run=run), 10)
    assert entered.wait(5)
    executor.submit(prepare_slow(record, delay=0), 5)
    with pytest.raises(RuntimeError, match="Ошибка хранения"):
        executor.close(cancel=True)
    assert all(worker.done() for worker in executor._workers)
