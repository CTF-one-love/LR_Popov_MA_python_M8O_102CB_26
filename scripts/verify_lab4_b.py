"""Общий Quality Gate ЛР-4Б с защитой отчётов всех прежних этапов."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".artifacts"
REPORT = ARTIFACTS / "reports/lab4/stage-b-test-results.md"
PERF = REPORT.with_name("stage-b-performance-results.md")
PUBLISHED = ROOT / "docs/lab4"


def _snapshot() -> dict[str, str]:
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (ROOT / "docs").rglob("*.md")
    }


def _run(module: str, *args: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=ROOT,
        env=dict(os.environ, PYTHONUTF8="1"),
        check=False,
    ).returncode


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


def main() -> int:
    """Опубликовать только новые отчёты и только после полного PASS."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    if sys.version_info < (3, 14):  # noqa: UP036
        REPORT.write_text("**FAIL:** требуется Python 3.14+.\n", encoding="utf-8")
        return 1
    before = _snapshot()
    cov = ARTIFACTS / "lab4-stage-b-coverage.json"
    junit = ARTIFACTS / "lab4-stage-b-pytest.xml"
    for path in (cov, junit, PERF, ARTIFACTS / "release-verification.json"):
        path.unlink(missing_ok=True)
    checks = [
        ("Ruff lint", "ruff", ("check", ".")),
        ("Ruff format", "ruff", ("format", "--check", ".")),
        ("mypy", "mypy", ("src",)),
        ("Корпус", "lab2", ("check-corpus",)),
        (
            "pytest + coverage",
            "pytest",
            (
                "-q",
                "--cov=lab1",
                "--cov=lab2",
                "--cov=lab3",
                "--cov=lab4",
                "--cov-branch",
                "--cov-fail-under=90",
                "--cov-report=term-missing",
                f"--cov-report=json:{cov}",
                f"--junitxml={junit}",
            ),
        ),
        ("Benchmark ЛР-1", "scripts.benchmark", ()),
        ("Эксперимент ЛР-2", "scripts.evaluate_similarity", ()),
        ("Benchmark ЛР-2", "scripts.benchmark_similarity", ("--runs", "3")),
        ("Benchmark ЛР-3", "scripts.benchmark_lab3", ("--runs", "3")),
        ("Benchmark SQLite", "scripts.benchmark_lab3_persistence", ("--runs", "3")),
        ("Benchmark ЛР-4", "scripts.benchmark_lab4", ("--runs", "3", "--stage-b")),
        ("Wheel вне исходников", "scripts.verify_release", ()),
    ]
    outcomes = []
    for label, module, options in checks:
        print(f"\n--- {label} ---", flush=True)
        outcomes.append((label, _run(module, *options)))
    lines = [
        "# Проверка ЛР-4Б",
        "",
        f"- Python: {platform.python_version()}",
        f"- ОС: {platform.platform()}",
        "",
    ]
    lines.extend(
        f"- {name}: {_version(name)}"
        for name in (
            "ruff",
            "mypy",
            "pytest",
            "pytest-cov",
            "coverage",
            "build",
            "setuptools",
        )
    )
    if cov.exists():
        data = json.loads(cov.read_text(encoding="utf-8"))
        lines.append(f"- Покрытие проекта: {data['totals']['percent_covered']:.2f}%.")
        for lab in ("lab1", "lab2", "lab3", "lab4"):
            summaries = [
                v["summary"]
                for p, v in data["files"].items()
                if lab in Path(p.replace("\\", "/")).parts
            ]
            total = sum(s["num_statements"] + s["num_branches"] for s in summaries)
            covered = sum(s["covered_lines"] + s["covered_branches"] for s in summaries)
            percent = 100 * covered / total if total else 0.0
            lines.append(f"- Покрытие {lab}: {percent:.2f}%.")
            outcomes.append((f"Coverage {lab} ≥ 90%", int(percent < 90)))
    else:
        outcomes.append(("Coverage по пакетам", 1))
    if junit.exists():
        root = ElementTree.parse(junit).getroot()
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        totals = {
            key: sum(int(s.get(key, "0")) for s in suites)
            for key in ("tests", "failures", "errors", "skipped")
        }
        passed = totals["tests"] - sum(
            totals[k] for k in ("failures", "errors", "skipped")
        )
        lines.append(
            f"- Тестов: {totals['tests']}; пройдено: {passed}; "
            f"ошибок: {totals['errors']}; провалов: {totals['failures']}; "
            f"пропущено: {totals['skipped']}."
        )
        outcomes.append(
            ("Все тесты выполнены", int(passed == 0 or passed != totals["tests"]))
        )
    else:
        outcomes.append(("JUnit", 1))
    outcomes.append(("Исторические отчёты неизменны", int(before != _snapshot())))
    outcomes.append(("Новый отчёт измерений", int(not PERF.is_file())))
    outcomes.append(
        (
            "Отчёт установки wheel",
            int(not (ARTIFACTS / "release-verification.json").is_file()),
        )
    )
    ok = all(code == 0 for _, code in outcomes)
    lines.extend(
        [
            "",
            "| Проверка | Результат |",
            "|---|---|",
            *[
                f"| {label} | {'PASS' if code == 0 else 'FAIL'} |"
                for label, code in outcomes
            ],
            "",
            f"**Итог: {'PASS' if ok else 'FAIL'}**",
            "",
        ]
    )
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    if args.publish and ok:
        PUBLISHED.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PERF, PUBLISHED / PERF.name)
        shutil.copyfile(
            ARTIFACTS / "release-verification.json",
            PUBLISHED / "stage-b-release-verification.json",
        )
        shutil.copyfile(REPORT, PUBLISHED / REPORT.name)
    print(f"Отчёт: {REPORT.relative_to(ROOT)}")
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
