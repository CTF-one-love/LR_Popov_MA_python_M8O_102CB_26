import json
import shutil
from contextlib import closing
from pathlib import Path

import pytest

from lab1.assignments import load_assignments
from lab1.sources import JSONLSource
from lab2.cli import main
from lab2.comparison import FeatureIndex, compare
from lab2.corpus import load_labels
from lab2.models import IndexedSubmission
from lab2.pipeline import iter_features

DATA = Path(__file__).resolve().parents[1] / "data/lab2"


@pytest.fixture(scope="module")
def index():
    with closing(
        iter_features(
            JSONLSource(DATA / "corpus.jsonl"),
            load_assignments(DATA / "assignments.json"),
        )
    ) as stream:
        items = list(stream)
    assert all(isinstance(x, IndexedSubmission) for x in items)
    return FeatureIndex(items)


def test_corpus(index):
    labels = load_labels(DATA, index)
    assert len(index) == 41
    assert len(labels) == 62
    assert sum(p.template_only for p in labels) == 10
    assert sum(p.split == "tuning" for p in labels) == 31
    assert sum(p.split == "evaluation" for p in labels) == 31
    for method in ("token", "ast"):
        left = index.get("lab2-sum-f1-base")
        right = index.get("lab2-sum-f1-copy")
        assert compare(left, right, method).score == 1.0


@pytest.mark.parametrize(
    "mutation",
    [
        "overlap",
        "pair_cross",
        "parent_cross",
        "duplicate_pair",
        "wrong_label",
        "missing_origin",
    ],
)
def test_corpus_rejects_invalid_metadata(tmp_path, index, mutation):
    shutil.copytree(DATA, tmp_path / "data")
    folder = tmp_path / "data"
    if mutation == "overlap":
        path = folder / "split.json"
        split = json.loads(path.read_text(encoding="utf-8"))
        split["evaluation"].append(split["tuning"][0])
        path.write_text(json.dumps(split), encoding="utf-8")
    elif mutation in {"pair_cross", "duplicate_pair", "wrong_label"}:
        path = folder / "pairs.jsonl"
        rows = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        if mutation == "pair_cross":
            rows[0]["split"] = "evaluation"
        elif mutation == "wrong_label":
            rows[0]["derivation_relation"] = False
        else:
            rows.append(rows[0])
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    else:
        path = folder / "provenance.jsonl"
        rows = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        if mutation == "parent_cross":
            rows[1]["source_submission_id"] = "lab2-sum-f4-base"
        else:
            rows.pop()
        path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    with pytest.raises(ValueError):
        load_labels(folder, index)


def test_cli_check(capsys):
    assert main(["check-corpus", "--format", "json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["accepted"] == 41
    assert result["labeled_pairs"] == 62
    assert result["ast_errors"] == 0
    assert len(result["repeated_versions"]) == 1


def test_cli_top_k(capsys):
    assert (
        main(
            [
                "top-k",
                "lab2-sum-f1-base",
                "--method",
                "ast",
                "--k",
                "2",
                "--format",
                "json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert len(result["reports"]) == 2
    assert result["reports"][0]["score"] == 1.0


def test_cli_pair_output(tmp_path, capsys):
    path = tmp_path / "reports.jsonl"
    args = ["compare", "--method", "token", "--output", str(path)]
    assert main(args) == 0
    summary = json.loads(capsys.readouterr().err)
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == summary["pairs"] == 405
    assert all(row["left_id"] != row["right_id"] for row in rows)
    assert main(args) == 2
    assert "error" in json.loads(capsys.readouterr().err)


def test_cli_unknown_id(capsys):
    assert main(["top-k", "unknown", "--method", "token"]) == 2
    assert "error" in json.loads(capsys.readouterr().err)


def test_cli_text_summary(capsys):
    assert main(["check-corpus"]) == 0
    text = capsys.readouterr().out
    assert "Принято сдач:" in text
    assert "Размечено пар:" in text
    assert "62" in text


@pytest.mark.parametrize("method", ["token", "ast"])
def test_cli_text_details(capsys, method):
    args = ["top-k", "lab2-sum-f1-base", "--method", method, "--k", "3"]
    assert main(args) == 0
    text = capsys.readouterr().out
    assert "100.00%" in text
    assert "lab2-sum-f1-copy" in text
    assert "Основания:" not in text
    assert main([*args, "--details"]) == 0
    details = capsys.readouterr().out
    assert "Основания:" in details
    assert "Шаблон" in details
    assert " -> " in details
    assert "не является доказательством" in details
