from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest

from lab1.errors import FormatError, SchemaError
from lab1.parser import parse_json
from lab1.validation import validate_submission


def test_valid_submission_preserves_original(raw: dict[str, Any]) -> None:
    original = deepcopy(raw)
    submission = validate_submission(raw)
    assert raw == original
    assert submission.timestamp == datetime(2026, 1, 1, 9, tzinfo=UTC)
    assert submission.text == raw["text"]
    assert submission.code == raw["code"]
    raw["ai_declaration"]["details"] = "изменено после приёма"
    assert submission.ai_declaration.details == ""
    with pytest.raises(FrozenInstanceError):
        submission.text = "новый текст"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        submission.ai_declaration.used = True  # type: ignore[misc]


@pytest.mark.parametrize(
    "field",
    [
        "submission_id",
        "student_id",
        "assignment_id",
        "timestamp",
        "text",
        "code",
        "ai_declaration",
    ],
)
def test_missing_required_field(raw: dict[str, Any], field: str) -> None:
    del raw[field]
    with pytest.raises(SchemaError) as error:
        validate_submission(raw)
    assert error.value.code == "schema_error"
    assert error.value.field == field
    assert error.value.message


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("submission_id", ""),
        ("student_id", " \t"),
        ("assignment_id", ""),
        ("student_id", 123),
        ("submission_id", False),
        ("assignment_id", None),
        ("text", ["a"]),
        ("code", 42),
        ("timestamp", False),
        ("timestamp", "2026-01-01T09:00:00"),
        ("timestamp", "2026-02-30T09:00:00Z"),
        ("timestamp", "2026-01-01T09:00:00+00:90"),
        ("timestamp", "2026-01-01T09:00:00+24:00"),
        ("timestamp", "0001-01-01T00:00:00+01:00"),
        ("timestamp", "2026-01-01T09:00:00.1234567Z"),
        ("text", "\ud800"),
        ("ai_declaration", None),
    ],
)
def test_invalid_field(raw: dict[str, Any], field: str, value: object) -> None:
    raw[field] = value
    with pytest.raises(SchemaError) as error:
        validate_submission(raw)
    assert error.value.field == field


@pytest.mark.parametrize("value", [None, [], "record", 5, True])
def test_non_object(value: object) -> None:
    with pytest.raises(SchemaError) as error:
        validate_submission(value)
    assert error.value.field == "$"


def test_unknown_field_is_rejected_without_echoing_it(raw: dict[str, Any]) -> None:
    raw["synthetic-private-key-name"] = "example"
    with pytest.raises(SchemaError) as error:
        validate_submission(raw)
    assert error.value.field == "$"
    assert "synthetic-private-key-name" not in error.value.message


def test_non_string_key(raw: dict[str, Any]) -> None:
    invalid = {**raw, 1: "value"}
    with pytest.raises(SchemaError):
        validate_submission(invalid)


@pytest.mark.parametrize(
    ("declaration", "field"),
    [
        ({"used": 1, "details": ""}, "ai_declaration.used"),
        ({"used": "false", "details": ""}, "ai_declaration.used"),
        ({"used": False, "details": None}, "ai_declaration.details"),
        ({"used": False}, "ai_declaration.details"),
        ({"details": ""}, "ai_declaration.used"),
        ({"used": False, "details": "", "extra": 1}, "ai_declaration"),
    ],
)
def test_declaration_structure(
    raw: dict[str, Any], declaration: object, field: str
) -> None:
    raw["ai_declaration"] = declaration
    original = deepcopy(raw)
    with pytest.raises(SchemaError) as error:
        validate_submission(raw)
    assert error.value.field == field
    assert raw == original


def test_empty_explanation_is_a_future_analysis_signal(raw: dict[str, Any]) -> None:
    raw["ai_declaration"] = {"used": True, "details": ""}
    assert validate_submission(raw).ai_declaration.used is True


@pytest.mark.parametrize(
    "line",
    [
        "",
        "{",
        '{"a":1,"a":2}',
        '{"a":{"x":1,"x":2}}',
        '{"a":NaN}',
        '{"a":Infinity}',
    ],
)
def test_invalid_json(line: str) -> None:
    with pytest.raises(FormatError) as error:
        parse_json(line)
    assert error.value.code == "format_error"
    assert error.value.field == "$"


def test_valid_json_with_invalid_schema_is_not_format_error() -> None:
    with pytest.raises(SchemaError):
        validate_submission(parse_json("[]"))


def test_parser_recursion_failure_is_reported() -> None:
    with (
        patch("lab1.parser.json.loads", side_effect=RecursionError),
        pytest.raises(FormatError),
    ):
        parse_json("[]")
