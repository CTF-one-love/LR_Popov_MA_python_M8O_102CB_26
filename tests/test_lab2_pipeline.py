import json
from contextlib import closing, contextmanager

import pytest
from test_lab2_features import make_item

from lab1.analysis_models import Assignment
from lab1.assignments import InMemoryAssignmentCatalog
from lab1.sources import InMemorySource, JSONLSource
from lab2.comparison import FeatureIndex, compare
from lab2.models import IndexedSubmission, RecordError
from lab2.pipeline import Duplicate, iter_features


def raw(sid="a", student="s", assignment="lab2", code="x = 1"):
    return json.dumps(
        {
            "submission_id": sid,
            "student_id": student,
            "assignment_id": assignment,
            "timestamp": "2026-01-01T00:00:00Z",
            "text": "",
            "code": code,
            "ai_declaration": {"used": False, "details": ""},
        }
    )


def catalog():
    return InMemoryAssignmentCatalog([Assignment("lab2", "Test", ())])


@pytest.mark.parametrize("kind", ["memory", "jsonl"])
def test_sources_contract(kind, tmp_path):
    lines = [raw(), "broken", raw(), raw(code="y = 2"), raw("b", "t")]
    if kind == "memory":
        source = InMemorySource(lines)
    else:
        path = tmp_path / "data.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        source = JSONLSource(path)
    results = list(iter_features(source, catalog()))
    assert [type(x) for x in results] == [
        IndexedSubmission,
        RecordError,
        Duplicate,
        RecordError,
        IndexedSubmission,
    ]
    assert results[1].code == "format_error"
    assert results[3].code == "conflict"


def test_invalid_record_continues():
    rows = [b"\xff", "{}", raw(assignment="wrong"), raw()]
    results = list(iter_features(InMemorySource(rows), catalog()))
    assert [r.code for r in results[:3]] == [
        "format_error",
        "schema_error",
        "schema_error",
    ]
    assert isinstance(results[3], IndexedSubmission)


def test_generator_lazy_and_closes():
    events = []

    class Source:
        @contextmanager
        def open(self):
            events.append("open")
            try:

                def rows():
                    events.append("read1")
                    yield raw()
                    events.append("read2")
                    yield raw("b", "t")

                yield rows()
            finally:
                events.append("close")

    generator = iter_features(Source(), catalog())
    assert events == []
    with closing(generator) as stream:
        assert isinstance(next(stream), IndexedSubmission)
        assert events == ["open", "read1"]
    assert events == ["open", "read1", "close"]


def test_generator_closes_on_consumer_error():
    events = []

    class Source:
        @contextmanager
        def open(self):
            try:
                yield iter([raw()])
            finally:
                events.append("closed")

    with (
        pytest.raises(RuntimeError),
        closing(iter_features(Source(), catalog())) as stream,
    ):
        next(stream)
        raise RuntimeError("consumer")
    assert events == ["closed"]


def test_filtering_top_k_and_versions():
    a = make_item("x = 1", "a", student="same")
    b = make_item("x = 1", "b", student="same")
    c = make_item("x = 1", "c", assignment="other")
    d = make_item("x = 1", "d")
    e = make_item("x = 1", "e")
    index = FeatureIndex([a, b, c, e, d])
    assert len(index) == 5
    assert [x.right_id for x in index.top_k("a", "token", 2)] == ["d", "e"]
    assert len(list(index.pairs("ast"))) == 5
    assert index.repeated_versions()[0].submission_ids == ("a", "b")
    for other in (a, b, c):
        with pytest.raises(ValueError, match="правилам"):
            compare(a, other, "token")
    with pytest.raises(ValueError):
        index.top_k("a", "ast", 0)
    with pytest.raises(KeyError):
        index.get("unknown")
    with pytest.raises(ValueError):
        FeatureIndex([a, a])


def test_top_k_ignores_undefined():
    a = make_item("x = 1", "a")
    b = make_item("x = (", "b")
    c = make_item("x = 1", "c")
    index = FeatureIndex([a, b, c])
    assert [r.right_id for r in index.top_k("a", "ast", 10)] == ["c"]
