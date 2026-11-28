from dataclasses import replace
from pathlib import Path

import pytest
from test_lab2_features import make_item

from lab2.cli import _index
from lab2.comparison import FeatureIndex, compare, eligible
from lab2.corpus import LabeledPair, load_labels
from lab2.evaluation import (
    Observation,
    choose_threshold,
    metrics,
    observe,
    outcome,
    review_required,
)


def observation(score, actual, split="tuning"):
    left = make_item("x=1")
    right = make_item("x=1", "b")
    report = replace(compare(left, right, "token"), score=score)
    return Observation(LabeledPair("a", "b", split, actual, False), report)


@pytest.mark.parametrize("score,expected", [(0.5, True), (0.49, False), (None, None)])
def test_review_signal(score, expected):
    assert review_required(score, 0.5) is expected


@pytest.mark.parametrize("threshold", [-0.01, 1.01])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        review_required(0.5, threshold)


def test_metrics_and_undefined():
    rows = [
        observation(s, a)
        for s, a in [
            (0.8, True),
            (0.8, False),
            (0.1, True),
            (0.1, False),
            (None, True),
            (None, False),
        ]
    ]
    result = metrics(rows, 0.5)
    assert (result.tp, result.fp, result.fn, result.tn) == (1, 1, 1, 1)
    assert result.unknown_positive == result.unknown_negative == 1
    assert result.precision == result.recall == result.f1 == 0.5
    assert result.unknown_rate == pytest.approx(1 / 3)
    assert [outcome(r, 0.5) for r in rows] == [
        "TP",
        "FP",
        "FN",
        "TN",
        "undefined",
        "undefined",
    ]


def test_no_defined_results():
    result = metrics([observation(None, True)], 0.5)
    assert result.precision is result.recall is result.f1 is None
    assert result.unknown_rate == 1
    with pytest.raises(ValueError):
        metrics([], 0.5)


def test_threshold_tie_and_leakage():
    tuning = [observation(0.8, True), observation(0.2, False)]
    assert choose_threshold(tuning) == 0.8
    with pytest.raises(ValueError):
        choose_threshold([*tuning, observation(1, True, "evaluation")])
    with pytest.raises(ValueError):
        choose_threshold([])
    assert choose_threshold([observation(None, True)]) == 1.0


@pytest.mark.parametrize("method", ["token", "ast"])
def test_optimized_top_k_preserves_complete_reports(method):
    left = make_item("x=1\nprint(x)")
    items = [
        left,
        make_item("x=1\nprint(x)", "z"),
        make_item("x=1\nprint(x)", "b"),
        make_item("y=2", "c"),
        make_item("x=1", "d", student="a"),
        make_item("x=1", "e", assignment="other"),
        make_item("if (", "f"),
        make_item("", "g"),
    ]
    index = FeatureIndex(items)
    expected = [compare(left, item, method) for item in items if eligible(left, item)]
    expected = [r for r in expected if r.score is not None]
    expected.sort(key=lambda r: (-(r.score or 0.0), r.right_id))
    for k in (1, 2, 5, 20):
        assert index.top_k("a", method, k) == expected[:k]
    assert index.top_k("a", method, 2)[0].right_id == "b"


def test_empty_and_incompatible_config():
    left = make_item("")
    right = make_item("", "b")
    assert FeatureIndex([left, right]).top_k("a", "token", 5) == []
    with pytest.raises(ValueError):
        FeatureIndex([left, replace(right, template_version="new")]).top_k(
            "a", "ast", 5
        )


def test_fixed_corpus_experiment():
    directory = Path("data/lab2")
    index, _ = _index(directory / "corpus.jsonl", directory / "assignments.json")
    labels = load_labels(directory, index)
    for method in ("token", "ast"):
        tuning = observe(index, [p for p in labels if p.split == "tuning"], method)
        evaluation = observe(
            index, [p for p in labels if p.split == "evaluation"], method
        )
        threshold = choose_threshold(tuning)
        result = metrics(evaluation, threshold)
        assert len(tuning) == len(evaluation) == 31
        assert result.tp + result.fp + result.fn + result.tn == 30
        assert result.unknown_negative == 1
        for k in (1, 3, 100):
            left = index.get("lab2-sum-f1-base")
            expected = []
            for pair in index.pairs(method):
                if pair.left_id == left.submission_id:
                    expected.append(pair)
                elif pair.right_id == left.submission_id:
                    expected.append(compare(left, index.get(pair.left_id), method))
            expected = [r for r in expected if r.score is not None]
            expected.sort(key=lambda r: (-(r.score or 0.0), r.right_id))
            assert index.top_k(left.submission_id, method, k) == expected[:k]


@pytest.mark.parametrize("method", ["token", "ast"])
def test_template_change_updates_report(method):
    code = "x = 1\nprint(x)"
    before = compare(make_item(code), make_item(code, "b"), method)
    after = compare(
        make_item(code, lines=("x = 1",)),
        make_item(code, "b", lines=("x = 1",)),
        method,
    )
    assert before.template_version != after.template_version
    assert after.left_template.matched_lines == (1,)
    assert before.score == after.score == 1
    assert after.union_size < before.union_size
