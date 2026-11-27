import json
import subprocess
import sys
from pathlib import Path

import pytest

from lab1.cli import main

_DATA = Path(__file__).resolve().parents[1] / "data"


def test_valid_fixture(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["import", str(_DATA / "submissions.jsonl")]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "accepted": 2,
        "duplicate": 1,
        "errors": [],
    }


def test_mixed_fixture(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["import", str(_DATA / "invalid_submissions.jsonl")]) == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["accepted"], report["duplicate"]) == (2, 1)
    assert [(e["line"], e["code"]) for e in report["errors"]] == [
        (2, "format_error"),
        (3, "schema_error"),
        (4, "conflict"),
        (5, "schema_error"),
        (6, "schema_error"),
    ]
    assert all(set(e) == {"line", "code", "field", "message"} for e in report["errors"])


def test_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "does-not-exist.jsonl"
    assert main(["import", str(path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert str(path) not in captured.err
    assert "Не удалось" in captured.err


def test_module_entrypoint() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "lab1", "import", str(_DATA / "submissions.jsonl")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert json.loads(result.stdout)["accepted"] == 2
