"""Повторы, отказоустойчивость и неизменяемая история ЛР-4А."""

import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from lab1.analysis_models import AnalysisReport, Assignment
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository
from lab4.diagnostics import summarize
from lab4.errors import ErrorCode, TransientError
from lab4.journal import Journal
from lab4.models import JobSpec, Plan, PlannedTask, Status
from lab4.pipeline import Pipeline
from lab4.planning import load_plan
from lab4.plugins import build_plugins
from lab4.retry import RetryPolicy

ROOT = Path(__file__).resolve().parents[1]


class Clock:
    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_plan(raw, *specs, policy=None, run_id="run"):
    service = SubmissionService(InMemorySubmissionRepository())
    first = service.accept(raw).record
    second = service.accept(dict(raw, submission_id="other", student_id="other")).record
    assignment = Assignment("lab-1", "Lab", ())
    return Plan(
        run_id,
        policy or RetryPolicy(),
        (first, second),
        tuple(PlannedTask(spec, assignment, "1.0.0") for spec in specs),
    )


def execute(journal, plan, **kwargs):
    clock = Clock()
    Pipeline(journal, clock=clock, pause=clock.sleep, sample=lambda: 0.5, **kwargs).run(
        plan.run_id, plan
    )
    return clock


def test_backoff_and_jitter():
    policy = RetryPolicy(5, 1, 2, 3, 0.2)
    assert policy.delay(1, 0) == pytest.approx(0.8)
    assert policy.delay(1, 1) == pytest.approx(1.2)
    assert policy.delay(2, 0.5) == 2
    assert policy.delay(3, 1) == 3
    for n, sample in [(0, 0.5), (5, 0.5), (1, -1), (1, 2)]:
        with pytest.raises(ValueError):
            policy.delay(n, sample)


@pytest.mark.parametrize(
    "options",
    [
        {"max_attempts": 0},
        {"max_attempts": 21},
        {"max_attempts": True},
        {"initial_delay": -1},
        {"jitter_ratio": 1.1},
        {"max_delay": float("inf")},
        {"multiplier": 0.5},
        {"initial_delay": "1"},
    ],
)
def test_invalid_policy(options):
    with pytest.raises(ValueError):
        RetryPolicy(**options)


@pytest.mark.parametrize(
    "options",
    [
        {"submission_id": ""},
        {"analyzer": "missing"},
        {"mode": "unknown"},
        {"fail_attempts": -1},
        {"timeout": float("nan")},
        {"analyzer": "ast"},
        {"against": "other"},
    ],
)
def test_invalid_job_spec(options):
    with pytest.raises(ValueError):
        JobSpec(**({"submission_id": "demo-001"} | options))


def test_retry_permanent_exhaustion_and_isolation(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(
        raw,
        JobSpec("demo-001", "fault", mode="transient", fail_attempts=2),
        JobSpec("demo-001", "fault", mode="permanent"),
        JobSpec("demo-001", "fault", mode="unavailable", fail_attempts=20),
        JobSpec("other", "length"),
    )
    clock = execute(journal, plan)
    jobs = journal.jobs("run")
    assert [(j.status, j.attempt_no, j.error_code) for j in jobs] == [
        (Status.SUCCEEDED, 3, None),
        (Status.FAILED, 1, "invalid_code"),
        (Status.FAILED, 3, "dependency_unavailable"),
        (Status.SUCCEEDED, 1, None),
    ]
    assert clock.sleeps == [0.5, 1.0, 0.5, 1.0]
    result = summarize(journal, "run")
    assert result["retries"] == 4
    assert result["attempts"] == 8
    events = journal.events("run")
    assert all(
        {
            "correlation_id",
            "job_id",
            "attempt_no",
            "status",
            "duration_ms",
            "error_code",
            "analyzer_version",
        }
        <= e.keys()
        for e in events
    )
    assert execute(journal, plan).sleeps == []
    assert journal.events("run") == events
    with pytest.raises(ValueError):
        journal.register(replace(plan, policy=RetryPolicy(1)))


def test_timeout_no_unsafe_retry(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001", "fault", mode="timeout", timeout=0.01))
    execute(journal, plan)
    job = journal.jobs("run")[0]
    assert (job.status, job.attempt_no, job.error_code) == (
        Status.TIMED_OUT,
        1,
        "timeout",
    )


def test_plugin_exception_does_not_leak_secrets(tmp_path, raw):
    secret = "TOKEN_SECRET_123"
    raw["code"] = secret

    class Broken:
        def run(self, *args):
            raise RuntimeError(secret)

    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001", "fault"), JobSpec("other"))
    plugins = build_plugins() | {"fault": Broken()}
    execute(journal, plan, plugins=plugins)
    assert [j.status for j in journal.jobs("run")] == [Status.FAILED, Status.SUCCEEDED]
    assert secret not in json.dumps(journal.events("run"))
    assert secret not in json.dumps(summarize(journal, "run"))
    assert journal.jobs("run")[0].error_code == "plugin_error"


def test_invalid_report_and_unknown_plugin(tmp_path, raw):
    class Broken:
        def run(self, *args):
            return AnalysisReport("wrong", "fault", "1.0.0")

    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001", "fault"), JobSpec("other"))
    execute(journal, plan, plugins={"fault": Broken()})
    assert [j.error_code for j in journal.jobs("run")] == [
        "invalid_report",
        "invalid_configuration",
    ]


def test_real_ast_invalid_code_and_pair(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    raw["code"] = "def ("
    plan = make_plan(raw, JobSpec("demo-001", "ast", against="other"))
    execute(journal, plan)
    assert journal.jobs("run")[0].error_code == "invalid_code"
    assert journal.jobs("run")[0].attempt_no == 1
    other = Journal(tmp_path / "ok.sqlite3")
    raw["code"] = "x = 1"
    plan = make_plan(raw, JobSpec("demo-001", "ast", against="other"))
    execute(other, plan)
    assert other.jobs("run")[0].status == Status.SUCCEEDED


def test_rollback_and_idempotent_result(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"))
    journal.register(plan)
    job = journal.jobs("run")[0]
    report = AnalysisReport("demo-001", "length", "1.0.0")
    journal.start(job.job_id, 100)
    with journal.database.transaction(write=True) as conn:
        conn.execute(
            "CREATE TRIGGER broken BEFORE INSERT ON lab4_reports "
            "BEGIN SELECT RAISE(ABORT, 'broken'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        journal.succeed(job.job_id, report, 101, 1000)
    assert journal.get(job.job_id).status == Status.RUNNING
    with pytest.raises(KeyError):
        journal.report(job.job_id)
    with journal.database.transaction(write=True) as conn:
        assert (
            conn.execute("SELECT status FROM lab4_attempts").fetchone()[0] == "running"
        )
        conn.execute("DROP TRIGGER broken")
    journal.succeed(job.job_id, report, 101, 1000)
    events = journal.events("run")
    journal.succeed(job.job_id, report, 102, 2000)
    assert journal.events("run") == events
    with pytest.raises(ValueError):
        journal.succeed(job.job_id, replace(report, analyzer_version="2"), 102, 2000)
    with journal.database.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM lab4_reports").fetchone()[0] == 1
    assert journal.report(job.job_id) == report


def _cli(db, *args):
    return subprocess.run(
        [sys.executable, "-m", "lab4", *args, "--db", str(db)],
        cwd=ROOT,
        env=dict(os.environ, PYTHONUTF8="1"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )


@pytest.mark.parametrize(
    "point,exit_code,attempts",
    [
        ("before-save", 73, 2),
        ("after-save", 74, 1),
    ],
)
def test_real_crash_restart_without_input_files(tmp_path, point, exit_code, attempts):
    config = tmp_path / "plan.json"
    config.write_text(
        json.dumps(
            {
                "run_id": "crash",
                "policy": {"initial_delay": 0, "jitter_ratio": 0},
                "jobs": [{"submission_id": "demo-001"}, {"submission_id": "demo-002"}],
            }
        ),
        encoding="utf-8",
    )
    source = tmp_path / "source.jsonl"
    source.write_bytes((ROOT / "data/submissions.jsonl").read_bytes())
    assignments = tmp_path / "assignments.json"
    assignments.write_bytes((ROOT / "data/assignments.json").read_bytes())
    db = tmp_path / "db.sqlite3"
    first = _cli(
        db,
        "run",
        "--config",
        str(config),
        "--source",
        str(source),
        "--assignments",
        str(assignments),
        "--crash",
        point,
    )
    assert first.returncode == exit_code, first.stderr
    journal = Journal(db)
    job = journal.jobs("crash")[0]
    assert not job.acknowledged
    expected = Status.RUNNING if point == "before-save" else Status.SUCCEEDED
    assert job.status == expected
    for path in (source, assignments, config):
        path.unlink()
    restored = _cli(db, "resume", "crash", "--format", "json")
    assert restored.returncode == 0, restored.stderr
    summary = json.loads(restored.stdout)
    assert summary["statuses"]["succeeded"] == 2
    assert journal.get(job.job_id).attempt_no == attempts
    assert journal.get(job.job_id).acknowledged
    with journal.database.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM lab4_reports").fetchone()[0] == 2
    before = journal.events("crash")
    assert _cli(db, "resume", "crash").returncode == 0
    assert journal.events("crash") == before
    assert _cli(db, "report", job.job_id).returncode == 0
    logs = _cli(db, "logs", "crash")
    assert logs.returncode == 0
    assert len(logs.stdout.splitlines()) == len(before)
    assert _cli(db, "diagnostics", "crash").returncode == 0


def test_crash_exhausts_budget(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"), policy=RetryPolicy(1))
    journal.register(plan)
    job = journal.jobs("run")[0]
    journal.start(job.job_id, 100)
    execute(journal, plan)
    assert journal.get(job.job_id).status == Status.FAILED
    assert journal.get(job.job_id).error_code == "interrupted"


def test_plan_invalid_rows_and_cli_errors(tmp_path):
    source = tmp_path / "source.jsonl"
    source.write_bytes((ROOT / "data/submissions.jsonl").read_bytes() + b"{}\n")
    plan = load_plan(
        ROOT / "examples/lab4-plan.json", source, ROOT / "data/assignments.json"
    )
    assert plan.intake_errors == ((4, "schema_error"),)
    db = tmp_path / "db.sqlite3"
    assert _cli(db, "report", "missing").returncode == 2
    assert _cli(db, "resume", "missing").returncode == 2
    assert (
        _cli(
            db,
            "run",
            "--config",
            str(ROOT / "examples/lab4-plan.json"),
            "--source",
            str(source),
            "--assignments",
            str(ROOT / "data/assignments.json"),
        ).returncode
        == 1
    )
    assert Journal(db).intake_errors("lab4-demo") == [[4, "schema_error"]]


def test_guard_and_database_unavailable(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"))
    with journal.database.execution_guard(), pytest.raises(sqlite3.OperationalError):
        execute(journal, plan)
    assert _cli(tmp_path, "resume", "run").returncode == 2


def test_transient_code_restriction():
    with pytest.raises(ValueError):
        TransientError(ErrorCode.INVALID_CODE)


def test_cli_in_process(tmp_path, capsys, monkeypatch):
    import runpy

    from lab4.cli import main

    db = str(tmp_path / "cli.sqlite3")
    args = ["--db", db]
    assert (
        main(
            [
                "run",
                "--config",
                str(ROOT / "examples/lab4-plan.json"),
                "--source",
                str(ROOT / "data/submissions.jsonl"),
                "--assignments",
                str(ROOT / "data/assignments.json"),
                *args,
            ]
        )
        == 1
    )
    assert "повторов: 1" in capsys.readouterr().out
    job = Journal(Path(db)).jobs("lab4-demo")[0]
    assert main(["report", job.job_id, *args]) == 0
    assert json.loads(capsys.readouterr().out)["kind"] == "analysis"
    assert main(["logs", "lab4-demo", *args]) == 0
    assert "correlation_id" in capsys.readouterr().out
    assert main(["diagnostics", "lab4-demo", "--format", "json", *args]) == 0
    assert json.loads(capsys.readouterr().out)["retries"] == 1
    assert main(["resume", "lab4-demo", *args]) == 1
    assert main(["report", "missing", *args]) == 2
    monkeypatch.setattr(sys, "argv", ["lab4", "diagnostics", "lab4-demo", *args])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("lab4", run_name="__main__")
    assert exc.value.code == 0


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"run_id": "", "policy": {}, "jobs": []},
        {"run_id": "x", "policy": [], "jobs": []},
        {"run_id": "x", "policy": {}, "jobs": []},
        {"run_id": "x", "policy": {}, "jobs": [{"submission_id": "unknown"}]},
        {
            "run_id": "x",
            "policy": {},
            "jobs": [
                {"submission_id": "demo-001", "analyzer": "ast", "against": "missing"},
            ],
        },
    ],
)
def test_invalid_plan(tmp_path, config):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError):
        load_plan(path, ROOT / "data/submissions.jsonl", ROOT / "data/assignments.json")


def test_journal_rejects_illegal_transitions(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"), policy=RetryPolicy(2))
    journal.register(plan)
    job = journal.jobs("run")[0]
    report = AnalysisReport("demo-001", "length", "1.0.0")
    with pytest.raises(KeyError):
        journal.get("missing")
    with pytest.raises(KeyError):
        journal.intake_errors("missing")
    with pytest.raises(ValueError):
        journal.acknowledge(job.job_id, 0)
    with pytest.raises(ValueError):
        journal.succeed(job.job_id, report, 0, 0)
    with pytest.raises(ValueError):
        journal.fail(job.job_id, ErrorCode.PLUGIN_ERROR, 0, 0)
    journal.start(job.job_id, 1)
    with pytest.raises(ValueError):
        journal.start(job.job_id, 1)
    journal.fail(job.job_id, ErrorCode.TRANSIENT, 2, 1, retry_at=3)
    with pytest.raises(ValueError):
        journal.start(job.job_id, 2)
    journal.start(job.job_id, 3)
    journal.succeed(job.job_id, report, 4, 1)
    from lab1.analysis_models import RubricFeedback

    with pytest.raises(ValueError):
        journal.succeed(
            job.job_id,
            replace(
                report,
                rubric_feedback=(RubricFeedback("x", "x"),),
            ),
            4,
            1,
        )
    journal.acknowledge(job.job_id, 4)
    before = journal.events("run")
    journal.acknowledge(job.job_id, 5)
    assert journal.events("run") == before
    with pytest.raises(ValueError):
        journal.register(
            make_plan(dict(raw, code="changed"), JobSpec("demo-001"), run_id="conflict")
        )
    with pytest.raises(KeyError):
        journal.policy("conflict")


def test_cancelled_and_plugin_error_types(tmp_path, raw):
    from concurrent.futures import CancelledError

    from lab1.analysis import AnalysisError

    class Broken:
        def run(self, *args):
            spec = args[0].spec
            if spec.mode == "ok":
                raise CancelledError()
            if spec.mode == "permanent":
                raise ValueError("bad")
            raise AnalysisError("bad", "secret")

    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(
        raw,
        *(
            JobSpec("demo-001", "fault", mode=mode)
            for mode in ("ok", "permanent", "transient")
        ),
    )
    execute(journal, plan, plugins={"fault": Broken()})
    assert [job.error_code for job in journal.jobs("run")] == [
        "cancelled",
        "invalid_configuration",
        "plugin_error",
    ]


def test_persisted_retry_deadline_and_failure_guard(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"), policy=RetryPolicy(2))
    journal.register(plan)
    job = journal.jobs("run")[0]
    journal.start(job.job_id, 98)
    with pytest.raises(ValueError):
        journal.fail(job.job_id, ErrorCode.PLUGIN_ERROR, 99, 1, status=Status.SUCCEEDED)
    with pytest.raises(ValueError):
        journal.fail(job.job_id, ErrorCode.INVALID_CODE, 99, 1, retry_at=101)
    journal.fail(job.job_id, ErrorCode.TRANSIENT, 99, 1, retry_at=101)
    clock = execute(Journal(journal.database.path), plan)
    assert clock.sleeps == [1]
    assert journal.get(job.job_id).attempt_no == 2
    assert journal.get(job.job_id).status == Status.SUCCEEDED


def test_retry_limit_enforced_by_journal(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"), policy=RetryPolicy(1))
    journal.register(plan)
    job = journal.jobs("run")[0]
    journal.start(job.job_id, 100)
    with pytest.raises(ValueError):
        journal.fail(job.job_id, ErrorCode.TRANSIENT, 101, 1, retry_at=102)
    journal.fail(job.job_id, ErrorCode.TRANSIENT, 101, 1)
    assert journal.get(job.job_id).status == Status.FAILED


def test_journal_rejects_bad_hash(tmp_path, raw):
    journal = Journal(tmp_path / "db.sqlite3")
    plan = make_plan(raw, JobSpec("demo-001"))
    plan = replace(plan, records=(replace(plan.records[0], submission_hash="bad"),))
    with pytest.raises(ValueError):
        journal.register(plan)
    with pytest.raises(KeyError):
        journal.policy("run")
