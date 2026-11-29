"""Quality Gate ЛР-2 без перезаписи результатов первой лабораторной."""

import json
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from xml.etree import ElementTree

_ROOT = Path(__file__).resolve().parents[1]
_REPORT = _ROOT / ".artifacts/reports/lab2/stage-b-test-results.md"
_ARTIFACTS = _ROOT / ".artifacts"


def _run(module: str, *args: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", module, *args], cwd=_ROOT, check=False
    ).returncode


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


def main() -> int:
    """Записать только фактические результаты и вернуть статус проверок."""
    _REPORT.parent.mkdir(parents=True, exist_ok=True)
    report = [
        "# Результаты локальной проверки. ЛР-2, часть Б",
        "",
        f"- Python: {platform.python_version()}",
        f"- ОС: {platform.system()}",
        "",
    ]
    # Прямой запуск скрипта не проверяет requires-python из pyproject.toml.
    if sys.version_info < (3, 14):  # noqa: UP036
        report.append("**FAIL:** требуется Python 3.14 или новее.")
        _REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
        return 1
    _ARTIFACTS.mkdir(exist_ok=True)
    junit_path = _ARTIFACTS / "lab2-stage-b-pytest.xml"
    coverage_path = _ARTIFACTS / "lab2-stage-b-coverage.json"
    junit_path.unlink(missing_ok=True)
    coverage_path.unlink(missing_ok=True)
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
                "--cov-branch",
                "--cov-report=term-missing",
                "--cov-fail-under=90",
                f"--cov-report=json:{coverage_path}",
                f"--junitxml={junit_path}",
            ),
        ),
    ]
    outcomes = []
    for label, module, args in checks:
        print(f"\n--- {label} ---", flush=True)
        outcomes.append((label, _run(module, *args)))
    # Порог по новому пакету проверяется отдельно: старые тесты не маскируют пробелы.
    code = (
        _run("coverage", "report", "--include=*/lab2/*", "--fail-under=90")
        if coverage_path.exists()
        else 1
    )
    outcomes.append(("Coverage ЛР-2 отдельно", code))
    report.extend(
        [
            "| Проверка | Результат |",
            "|---|---|",
            *[
                f"| {name} | {'PASS' if code == 0 else 'FAIL'} |"
                for name, code in outcomes
            ],
            "",
            "Версии инструментов:",
            "",
            *[
                f"- {name}: {_version(name)}"
                for name in ("ruff", "mypy", "pytest", "pytest-cov")
            ],
            "",
        ]
    )
    if junit_path.exists():
        root = ElementTree.parse(junit_path).getroot()
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        totals = {
            name: sum(int(suite.get(name, "0")) for suite in suites)
            for name in ("tests", "failures", "errors", "skipped")
        }
        passed = totals["tests"] - sum(
            totals[key] for key in ("failures", "errors", "skipped")
        )
        report.append(
            f"- Тестов: {totals['tests']}; пройдено: {passed}; "
            f"провалов: {totals['failures']}; ошибок: {totals['errors']}; "
            f"пропущено: {totals['skipped']}."
        )
    if coverage_path.exists():
        data = json.loads(coverage_path.read_text(encoding="utf-8"))
        coverage = data["totals"]["percent_covered"]
        report.append(f"- Покрытие всего проекта: {coverage:.2f}%.")
        summaries = [
            item["summary"]
            for path, item in data["files"].items()
            if "lab2" in Path(path.replace("\\", "/")).parts
        ]
        total = sum(x["num_statements"] + x["num_branches"] for x in summaries)
        covered = sum(x["covered_lines"] + x["covered_branches"] for x in summaries)
        if total:
            report.append(f"- Покрытие ЛР-2: {100 * covered / total:.2f}%.")
    for label, module in (
        ("Эксперимент качества", "scripts.evaluate_similarity"),
        ("Профилирование и нагрузка", "scripts.benchmark_similarity"),
    ):
        print(f"\n--- {label} ---", flush=True)
        status = _run(module)
        outcomes.append((label, status))
        report.append(f"- {label}: {'PASS' if status == 0 else 'FAIL'}.")
    report.extend(
        [
            "",
            "- [Метрики качества](experiment-results.md)",
            "- [Нагрузочные измерения](performance-results.md)",
        ]
    )
    passed_all = all(code == 0 for _, code in outcomes)
    report.extend(["", f"**Итог: {'PASS' if passed_all else 'FAIL'}**", ""])
    _REPORT.write_text("\n".join(report), encoding="utf-8")
    print("Отчёт: .artifacts/reports/lab2/stage-b-test-results.md")
    return 0 if passed_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
