"""Локальная проверка качества и безопасный отчёт для истории Git."""

import json
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from xml.etree import ElementTree

_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACTS = _ROOT / ".artifacts"
_REPORT = _ROOT / "docs/lab1/stage-b-test-results.md"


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
    """Проверить проект и вернуть ненулевой код при любом нарушении."""
    _REPORT.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "# Результаты локальной проверки. ЛР-1, часть Б",
        "",
        f"- Python: {platform.python_version()}",
        f"- ОС: {platform.system()}",
        "",
    ]
    # Скрипт запускается напрямую; ограничение установки пакета здесь не действует.
    if sys.version_info < (3, 14):  # noqa: UP036
        _REPORT.write_text(
            "\n".join(header + ["**FAIL:** требуется Python 3.14 или новее.\n"]),
            encoding="utf-8",
        )
        print("Для проверки требуется Python 3.14 или новее.")
        return 1

    _ARTIFACTS.mkdir(exist_ok=True)
    coverage_path = _ARTIFACTS / "coverage.json"
    junit_path = _ARTIFACTS / "pytest.xml"
    coverage_path.unlink(missing_ok=True)
    junit_path.unlink(missing_ok=True)
    checks = [
        ("Ruff lint", "ruff", ("check", ".")),
        ("Ruff format", "ruff", ("format", "--check", ".")),
        ("mypy", "mypy", ("src",)),
        (
            "pytest + coverage",
            "pytest",
            (
                "-q",
                "--cov=lab1",
                "--cov-branch",
                "--cov-report=term-missing",
                "--cov-report=json:.artifacts/coverage.json",
                "--cov-fail-under=90",
                "--junitxml=.artifacts/pytest.xml",
            ),
        ),
    ]
    outcomes: list[tuple[str, int]] = []
    for label, module, args in checks:
        print(f"\n--- {label} ---", flush=True)
        outcomes.append((label, _run(module, *args)))

    # В репозиторий включаются только сводные метрики, а не полный вывод тестов.
    report = header + [
        "| Проверка | Результат |",
        "|---|---|",
        *[f"| {name} | {'PASS' if code == 0 else 'FAIL'} |" for name, code in outcomes],
        "",
        "Версии инструментов:",
        "",
        *[
            f"- {name}: {_version(name)}"
            for name in ("ruff", "mypy", "pytest", "pytest-cov")
        ],
        "",
    ]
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
        report.extend(
            [
                f"- Тестов: {totals['tests']}; пройдено: {passed}; "
                f"провалов: {totals['failures']}; ошибок: {totals['errors']}; "
                f"пропущено: {totals['skipped']}.",
            ]
        )
    if coverage_path.exists():
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
        report.append(f"- Покрытие: {coverage['totals']['percent_covered']:.2f}%.")

    print("\n--- Benchmark ---", flush=True)
    result = subprocess.run(
        [sys.executable, str(_ROOT / "scripts/benchmark.py")],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode == 0:
        measurements = json.loads(result.stdout)
        report.extend(
            [
                f"- Нагрузка: {measurements['records']} записей, "
                f"{measurements['runs']} прогонов.",
                f"- Новые сдачи: {measurements['accepted_median_ms']} мс (медиана).",
                f"- Дубликаты: {measurements['duplicate_median_ms']} мс (медиана).",
                f"- LengthAnalyzer: {measurements['length_median_ms']} мс (медиана).",
                (
                    f"- TemplateAnalyzer: "
                    f"{measurements['template_median_ms']} мс (медиана)."
                ),
            ]
        )
        print(result.stdout)
    else:
        print(result.stderr, file=sys.stderr)
        report.append("- Benchmark: FAIL.")
    passed_all = all(code == 0 for _, code in outcomes) and result.returncode == 0
    report.extend(["", f"**Итог: {'PASS' if passed_all else 'FAIL'}**", ""])
    _REPORT.write_text("\n".join(report), encoding="utf-8")
    print("Отчёт: docs/lab1/stage-b-test-results.md")
    return 0 if passed_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
