import pytest

from lab1.analysis_models import Assignment
from lab1.validation import validate_submission
from lab2.comparison import compare
from lab2.models import LineRange
from lab2.pipeline import extract_features, template_version


def make_item(code, sid="a", student=None, assignment="lab2", lines=()):
    raw = {
        "submission_id": sid,
        "student_id": student or sid,
        "assignment_id": assignment,
        "timestamp": "2026-01-01T00:00:00Z",
        "text": "",
        "code": code,
        "ai_declaration": {"used": False, "details": ""},
    }
    return extract_features(
        validate_submission(raw), Assignment(assignment, "Test", tuple(lines))
    )


@pytest.mark.parametrize("method", ["token", "ast"])
def test_identical(method):
    left = make_item("x = 1\nprint(x)\n")
    right = make_item("x = 1\nprint(x)\n", "b")
    report = compare(left, right, method)
    assert report.score == 1.0
    assert report.intersection_size == report.union_size > 0
    assert report.evidence
    assert report.analyzer_version == "1.0.0"
    for match in report.evidence:
        for span in (*match.left, *match.right):
            assert 1 <= span.start_line <= span.end_line <= 2


@pytest.mark.parametrize("method", ["token", "ast"])
def test_comments_and_formatting(method):
    left = make_item("x=1\nprint(x)\n")
    right = make_item("# comment\n\nx = 1\nprint( x )\n", "b")
    assert compare(left, right, method).score == 1.0


def test_token_ngrams_and_evidence():
    item = make_item("a = 1\n# ignore\nb = 2\n")
    assert len(item.token.occurrences) == 4
    assert any(
        LineRange(1, 3) in locations for locations in item.token.occurrences.values()
    )


def test_jaccard_known_value():
    left = make_item("a = 1\nb = 2")
    right = make_item("a = 1\nb = 3", "b")
    result = compare(left, right, "token")
    assert result.intersection_size == 3
    assert result.union_size == 5
    assert result.score == pytest.approx(0.6)


def test_renaming():
    a = make_item("def solve(x):\n    y = x + 1\n    return y\n")
    b = make_item("def calculate(a):\n    b = a + 1\n    return b\n", "b")
    assert compare(a, b, "ast").score == 1.0
    assert compare(a, b, "token").score < 1.0


def test_ast_keeps_structure_and_literals():
    a = make_item("x = 1\nprint(x)\n")
    b = make_item("y = 2\nprint(y)\n", "b")
    c = make_item("while True:\n    break\n", "c")
    assert compare(a, b, "ast").score < 1.0
    assert compare(a, c, "ast").score == 0.0


@pytest.mark.parametrize("method", ["token", "ast"])
def test_empty(method):
    report = compare(make_item(""), make_item("# comment", "b"), method)
    assert report.score is None
    assert report.union_size == 0
    assert not report.evidence
    assert report.left_error is None


@pytest.mark.parametrize("method", ["token", "ast"])
def test_template_only(method):
    lines = ('print("ready")',)
    a = make_item('print("ready")\n', lines=lines)
    b = make_item('print("ready")\n', "b", lines=lines)
    report = compare(a, b, method)
    assert report.score is None
    assert report.left_template.matched_lines == (1,)
    assert report.left_template.ast_excluded_lines == (1,)


def test_template_not_joining_windows():
    a = make_item("x\nprint('ready')\ny = 1\n", lines=("print('ready')",))
    assert len(a.token.occurrences) == 1
    assert list(a.token.occurrences.values()) == [(LineRange(3, 3),)]


def test_ast_template_partial_statement():
    a = make_item("x = (\n    1\n)\n", lines=("    1",))
    assert a.template.matched_lines == (2,)
    assert a.template.ast_excluded_lines == ()
    assert a.ast.occurrences


def test_template_name_does_not_shift_normalization():
    lines = ("template_name = 10",)
    a = make_item("template_name = 10\nx = 2\n", lines=lines)
    b = make_item("y = 2\n", "b", lines=lines)
    assert compare(a, b, "ast").score == 1.0


def test_syntax_error_token_usable():
    a = make_item("x =\n")
    b = make_item("x = 1\n", "b")
    assert a.ast.error
    assert a.token.error is None
    assert compare(a, b, "ast").score is None
    assert compare(a, b, "token").score == 0.0


@pytest.mark.parametrize("code", ["x = (\n", "x = $\n", "  x = 1\n y = 2\n"])
def test_token_errors(code):
    a = make_item(code)
    assert a.token.error and a.ast.error
    assert compare(a, make_item("x = 1", "b"), "token").score is None


def test_template_version_changes():
    a = Assignment("lab2", "Title", ("x = 1", "y = 2"))
    b = Assignment("lab2", "Title", ("y = 2", "x = 1", "x = 1"))
    assert template_version(a) == template_version(b)
    c = make_item("x = 1", lines=("x = 1",))
    d = make_item("x = 1", "b")
    with pytest.raises(ValueError, match="конфигурации"):
        compare(c, d, "token")


def test_crlf_coordinates():
    item = make_item("# comment\r\nx = 1\r\n")
    assert list(item.token.occurrences.values()) == [(LineRange(2, 2),)]
