import io
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from lab1.sources import InMemorySource, JSONLSource, SubmissionSource


@pytest.fixture(params=["memory", "jsonl"])
def make_source(
    request: pytest.FixtureRequest, tmp_path: Path
) -> Callable[[tuple[bytes, ...]], SubmissionSource]:
    def create(lines: tuple[bytes, ...]) -> SubmissionSource:
        if request.param == "memory":
            return InMemorySource(lines)
        path = tmp_path / "source.jsonl"
        path.write_bytes(b"".join(lines))
        return JSONLSource(path)

    return create


def test_source_contract_order_and_reopen(
    make_source: Callable[[tuple[bytes, ...]], SubmissionSource],
) -> None:
    lines = (b"{}\n", b"\xff\n", b"\n")
    source = make_source(lines)
    for _ in range(2):
        with source.open() as stream:
            assert tuple(stream) == lines


def test_source_contract_empty(
    make_source: Callable[[tuple[bytes, ...]], SubmissionSource],
) -> None:
    with make_source(()).open() as stream:
        assert list(stream) == []


def test_source_contract_early_exit_and_reopen(
    make_source: Callable[[tuple[bytes, ...]], SubmissionSource],
) -> None:
    source = make_source((b"first\n", b"second\n"))
    with source.open() as stream:
        for line in stream:
            assert line == b"first\n"
            break
    with source.open() as stream:
        assert next(stream) == b"first\n"


@pytest.mark.parametrize("fail", [False, True])
def test_jsonl_releases_real_handle(fail: bool) -> None:
    handle = io.BytesIO(b"first\nsecond\n")
    source = JSONLSource(Path("synthetic.jsonl"))
    with patch.object(Path, "open", return_value=handle):
        if fail:
            with pytest.raises(RuntimeError, match="consumer failed"), source.open():
                raise RuntimeError("consumer failed")
        else:
            with source.open() as stream:
                for line in stream:
                    assert line == b"first\n"
                    break
    assert handle.closed
