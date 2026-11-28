"""Интеграция с моделями и анализаторами предыдущих лабораторных."""

from dataclasses import replace
from pathlib import Path

import pytest

from lab1.analysis_models import Assignment, Context
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository
from lab3.adapters import config_hash, prepare_lab1, prepare_similarity, prepare_slow
from lab3.executor import JobExecutor
from lab3.models import JobStatus, SimilarityReport
from lab3.repository import InMemoryJobRepository
from lab3.service import load_batch


@pytest.mark.parametrize("analyzer", ["length", "template", "ai-declaration"])
def test_existing_analyzers(raw, analyzer):
    repository = InMemorySubmissionRepository()
    record = SubmissionService(repository).accept(raw).record
    assignment = Assignment("lab-1", "Demo", ("print('demo')",))
    context = Context(assignment, repository)
    task = prepare_lab1(record, context, analyzer)
    assert task.config_hash == prepare_lab1(record, context, analyzer).config_hash
    assert (
        task.config_hash
        != prepare_lab1(
            record, Context(replace(assignment, title="Other"), repository), analyzer
        ).config_hash
    )
    with JobExecutor() as executor:
        key = executor.submit(task)
    result = executor.get(key)
    assert result.job.status == JobStatus.SUCCEEDED
    assert result.report.analyzer_id == analyzer


@pytest.mark.parametrize("method", ["token", "ast"])
def test_similarity_adapter(raw, method):
    repository = InMemorySubmissionRepository()
    service = SubmissionService(repository)
    left = service.accept(raw).record
    right = service.accept(
        dict(raw, submission_id="second", student_id="second")
    ).record
    assignment = Assignment("lab-1", "Demo", ())
    task = prepare_similarity(left, right, assignment, method)
    assert (
        task.config_hash
        != prepare_similarity(
            left,
            right,
            replace(assignment, allowed_template_lines=("print('demo')",)),
            method,
        ).config_hash
    )
    with JobExecutor() as executor:
        key = executor.submit(task)
    report = executor.get(key).report
    assert isinstance(report, SimilarityReport)
    assert report.pair.score == 1.0
    with pytest.raises(ValueError):
        prepare_similarity(left, left, assignment, method)
    with pytest.raises(ValueError):
        context = Context(replace(assignment, assignment_id="other"), repository)
        prepare_lab1(left, context, "length")
    with pytest.raises(ValueError):
        prepare_slow(left, delay=-1)
    assert config_hash({"b": 1, "a": 2}) == config_hash({"a": 2, "b": 1})


def test_repository_contract(raw):
    record = SubmissionService(InMemorySubmissionRepository()).accept(raw).record
    with JobExecutor() as executor:
        key = executor.submit(prepare_slow(record, delay=0))
    result = executor.get(key)
    repo = InMemoryJobRepository()
    with pytest.raises(KeyError):
        repo.save(result)
    repo.add(result)
    with pytest.raises(ValueError):
        repo.add(result)
    assert repo.get(key) == result
    repo.save(result)
    assert repo.all() == (result,)


def test_load_batch():
    batch = load_batch(Path("data/invalid_submissions.jsonl"))
    assert len(batch.records) == 2
    assert len(batch.errors) == 5
    assert batch.duplicates == 1
