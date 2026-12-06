"""Контракт нового plugin, ручной разбор и сохранность копии SQLite."""

import json
import sqlite3
from pathlib import Path

import pytest

from lab4.backup import copy_database
from lab4.cli import main
from lab4.decisions import DecisionRepository, Outcome
from lab4.journal import Journal
from lab4.pipeline import Pipeline
from lab4.planning import load_plan

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def completed(tmp_path):
    journal = Journal(tmp_path / "release.sqlite3")
    plan = load_plan(
        ROOT / "examples/lab4-release-plan.json",
        ROOT / "examples/lab4-release-submissions.jsonl",
        ROOT / "data/assignments.json",
    )
    Pipeline(journal).run(plan.run_id, plan)
    return journal, journal.jobs(plan.run_id)


def test_plugin_contract_and_no_automatic_decision(completed):
    journal, jobs = completed
    assert all(job.status == "succeeded" for job in jobs)
    report = journal.report(jobs[1].job_id)
    assert report.analyzer_id == "word-count"
    assert report.analyzer_version == "1.0.0"
    assert report.rubric_feedback[0].message == "Слов в тексте: 4."
    assert report.rubric_feedback[0].score is None
    repo = DecisionRepository(journal)
    assert all(repo.history(job.job_id) == () for job in jobs)
    Pipeline(journal).run("release-demo")
    assert repo.history(jobs[1].job_id) == ()
    assert journal.report(jobs[1].job_id) == report


def test_history_and_restart(completed):
    journal, jobs = completed
    key = jobs[0].job_id
    repo = DecisionRepository(journal)
    first = repo.add(key, "teacher-a", Outcome.NO_ISSUE, "Проверено")
    second = repo.add(key, "teacher-b", Outcome.NEEDS_CLARIFICATION, "Уточнить")
    assert first.decision_id != second.decision_id
    reopened = DecisionRepository(Journal(journal.database.path))
    assert reopened.history(key) == (first, second)
    assert first.created_at.utcoffset().total_seconds() == 0


@pytest.mark.parametrize(
    "teacher,outcome,rationale",
    [
        (" ", Outcome.NO_ISSUE, "ok"),
        ("teacher", Outcome.POLICY_VIOLATION, " \n\t"),
        ("teacher", "bad", "ok"),
    ],
)
def test_invalid_decision(completed, teacher, outcome, rationale):
    journal, jobs = completed
    repo = DecisionRepository(journal)
    key = jobs[0].job_id
    with pytest.raises(ValueError):
        repo.add(key, teacher, outcome, rationale)
    assert repo.history(key) == ()


def test_valid_violation_and_unknown_report(completed):
    journal, jobs = completed
    repo = DecisionRepository(journal)
    with pytest.raises(sqlite3.IntegrityError):
        repo.add("missing", "teacher", Outcome.NO_ISSUE, "")
    d = repo.add(jobs[0].job_id, "teacher", Outcome.POLICY_VIOLATION, "Обосновано")
    assert d.rationale == "Обосновано"


def test_student_view(completed):
    journal, jobs = completed
    repo = DecisionRepository(journal)
    for job in jobs:
        repo.add(job.job_id, "teacher-secret", Outcome.NO_ISSUE, "private-rationale")
        result = repo.student_view(job.job_id, "student-release")
        encoded = json.dumps(result)
        assert "release-002" not in encoded
        assert "teacher-secret" not in encoded
        assert "private-rationale" not in encoded
        assert result["feedback"][0]["outcome"] == "no_issue"
        with pytest.raises(ValueError):
            repo.student_view(job.job_id, "student-other")


def test_backup_restore(completed, tmp_path):
    journal, jobs = completed
    repo = DecisionRepository(journal)
    key = jobs[0].job_id
    decision = repo.add(key, "teacher", Outcome.NO_ISSUE, "")
    backup, restored = tmp_path / "backup.db", tmp_path / "restored.db"
    copy_database(journal.database.path, backup)
    copy_database(backup, restored)
    new = Journal(restored)
    assert new.jobs("release-demo") == jobs
    assert new.report(key) == journal.report(key)
    assert DecisionRepository(new).history(key) == (decision,)
    assert new.events("release-demo") == journal.events("release-demo")
    with pytest.raises(FileExistsError):
        copy_database(backup, restored)
    assert DecisionRepository(new).history(key) == (decision,)


def test_backup_invalid_sources(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_text("not sqlite", encoding="utf-8")
    dest = tmp_path / "dest.db"
    with pytest.raises(sqlite3.Error):
        copy_database(bad, dest)
    assert not dest.exists()
    with pytest.raises(ValueError):
        copy_database(dest, bad)
    with pytest.raises(ValueError):
        copy_database(bad, bad)
    empty = tmp_path / "empty.db"
    with sqlite3.connect(empty) as conn:
        conn.execute("CREATE TABLE wrong (id INTEGER)")
    conn.close()
    with pytest.raises(ValueError):
        copy_database(empty, dest)
    assert not dest.exists()


def test_cli_decisions_and_backup(completed, tmp_path, capsys):
    journal, jobs = completed
    key = jobs[0].job_id
    db = ["--db", str(journal.database.path)]
    assert main(["decide", key, "--teacher-id", "t", "--outcome", "no_issue", *db]) == 0
    assert json.loads(capsys.readouterr().out)["report_id"] == key
    assert main(["decisions", key, *db]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 1
    assert main(["student-report", key, "--student-id", "student-release", *db]) == 0
    assert json.loads(capsys.readouterr().out)["feedback"][0]["outcome"] == "no_issue"
    assert main(["student-report", key, "--student-id", "wrong", *db]) == 2
    capsys.readouterr()
    copy = str(tmp_path / "backup.db")
    assert main(["backup", copy, *db]) == 0
    assert main(["restore", copy, "--db", str(tmp_path / "restored.db")]) == 0
