"""Пакетный интерфейс и коды завершения."""

import json

import pytest

from lab3.cli import main


@pytest.mark.parametrize(
    "mode,status,code",
    [
        ("delay", "succeeded", 0),
        ("error", "failed", 1),
        ("hang", "timed_out", 1),
    ],
)
def test_slow_cli(capsys, mode, status, code):
    assert (
        main(
            [
                "batch",
                "data/submissions.jsonl",
                "--analyzer",
                "slow",
                "--mode",
                mode,
                "--timeout",
                "0.05" if mode == "hang" else "5",
                "--delay",
                "0.001",
                "--format",
                "json",
            ]
        )
        == code
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["accepted"] == 2 and payload["duplicate"] == 1
    assert payload["counts"][status] == 2


def test_text_cli(capsys):
    assert main(["batch", "data/invalid_submissions.jsonl"]) == 1
    text = capsys.readouterr().out
    assert "succeeded" in text and "Строка" in text
    assert main(["batch", "no-such-file"]) == 2


def test_similarity_cli(capsys):
    assert (
        main(
            [
                "batch",
                "data/lab2/corpus.jsonl",
                "--assignments",
                "data/lab2/assignments.json",
                "--analyzer",
                "ast",
                "--against",
                "lab2-sum-f1-base",
                "--format",
                "json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["skipped"] > 0 and payload["counts"]["succeeded"] > 0
    assert all(row["report"]["pair"] for row in payload["jobs"])


@pytest.mark.parametrize(
    "args",
    [
        ["--analyzer", "token"],
        ["--concurrency", "0"],
        ["--timeout", "nan"],
    ],
)
def test_invalid_cli(args):
    with pytest.raises(SystemExit) as exc:
        main(["batch", "data/submissions.jsonl", *args])
    assert exc.value.code == 2
