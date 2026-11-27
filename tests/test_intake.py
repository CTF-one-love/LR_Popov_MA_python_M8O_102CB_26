from copy import deepcopy
from typing import Any

import pytest

from lab1.errors import SchemaError, SubmissionConflictError
from lab1.hashing import submission_hash
from lab1.intake import SubmissionService
from lab1.models import IntakeStatus
from lab1.repository import InMemorySubmissionRepository
from lab1.validation import validate_submission


def test_accept_and_duplicate(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    service = SubmissionService(repository)
    original = deepcopy(raw)
    first = service.accept(raw)
    repeat = service.accept(deepcopy(raw))
    assert first.status is IntakeStatus.ACCEPTED
    assert repeat.status is IntakeStatus.DUPLICATE
    assert repeat.record is first.record
    assert repository.get(raw["submission_id"]) is first.record
    assert len(repository) == 1
    assert raw == original


def test_conflict_does_not_replace_original(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    service = SubmissionService(repository)
    first = service.accept(raw)
    raw["code"] = "different"
    with pytest.raises(SubmissionConflictError) as error:
        service.accept(raw)
    assert error.value.code == "conflict"
    assert error.value.field == "submission_id"
    assert repository.get(raw["submission_id"]) is first.record
    assert len(repository) == 1


def test_new_version_uses_new_id(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    service = SubmissionService(repository)
    first = service.accept(raw)
    raw["submission_id"] = "demo-002"
    raw["code"] = "different"
    second = service.accept(raw)
    assert second.status is IntakeStatus.ACCEPTED
    assert first.record.submission_hash != second.record.submission_hash
    assert len(repository) == 2


def test_direct_service_call_validates_before_storage(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    raw["student_id"] = ""
    with pytest.raises(SchemaError):
        SubmissionService(repository).accept(raw)
    assert len(repository) == 0


def test_repository_rejects_overwrite(raw: dict[str, Any]) -> None:
    repository = InMemorySubmissionRepository()
    record = SubmissionService(repository).accept(raw).record
    with pytest.raises(SubmissionConflictError):
        repository.add(record)
    assert len(repository) == 1
    assert repository.get(raw["submission_id"]) is record


def test_hash_stable_across_key_order_and_timezone(raw: dict[str, Any]) -> None:
    original = submission_hash(validate_submission(raw))
    reordered = dict(reversed(list(raw.items())))
    reordered["timestamp"] = "2026-01-01T12:00:00+03:00"
    reordered["ai_declaration"] = {"details": "", "used": False}
    assert submission_hash(validate_submission(reordered)) == original
    assert len(original) == 64


def test_hash_v1_regression(raw: dict[str, Any]) -> None:
    assert submission_hash(validate_submission(raw)) == (
        "320ce8702d7fae5a1408d1f55b17778e6596857cc419e835f38158ec4d7569b5"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("submission_id", "another-id"),
        ("student_id", "another-student"),
        ("assignment_id", "another-assignment"),
        ("timestamp", "2026-01-01T09:00:01Z"),
        ("text", "Учебный пример."),
        ("code", "print('demo')"),
        ("ai_declaration", {"used": True, "details": ""}),
        ("ai_declaration", {"used": False, "details": "details"}),
    ],
)
def test_hash_changes_with_content(
    raw: dict[str, Any], field: str, value: object
) -> None:
    original = submission_hash(validate_submission(raw))
    raw[field] = value
    assert submission_hash(validate_submission(raw)) != original
