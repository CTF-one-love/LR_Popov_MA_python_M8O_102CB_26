"""Повторные проверки пишут только новые локальные артефакты."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path


def test_legacy_quality_gates_target_artifacts():
    from scripts import verify, verify_lab2, verify_lab2_b, verify_lab3

    for path in (
        verify._REPORT,
        verify_lab2._REPORT,
        verify_lab2_b._REPORT,
        verify_lab3.REPORT,
    ):
        assert ".artifacts" in path.parts
        assert "docs" not in path.parts


def test_evaluation_does_not_modify_historical_reports():
    root = Path(__file__).resolve().parents[1]

    def snapshot():
        return {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (root / "docs").rglob("*.md")
        }

    before = snapshot()
    result = subprocess.run(
        [sys.executable, "-m", "scripts.evaluate_similarity"],
        cwd=root,
        capture_output=True,
        env=dict(os.environ, PYTHONUTF8="1"),
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert snapshot() == before
    assert (root / ".artifacts/reports/lab2/experiment-results.md").is_file()
