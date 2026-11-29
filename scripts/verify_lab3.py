"""Quality Gate ЛР-3А: сохраняет отдельный отчёт фактической проверки."""

import json
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / ".artifacts/reports/lab3/stage-a-test-results.md"
ARTIFACTS = ROOT / ".artifacts"


def _run(module: str, *args: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", module, *args], cwd=ROOT, check=False
    ).returncode


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


def main() -> int:
    """Проверить все пакеты, отдельно покрытие ЛР-3 и измерения."""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Результаты локальной проверки. ЛР-3, часть А",
        "",
        f"- Python: {platform.python_version()}",
        f"- ОС: {platform.system()}",
        "",
    ]
    # Прямой запуск скрипта возможен без установки пакета через pip.
    if sys.version_info < (3, 14):  # noqa: UP036
        lines.append("**FAIL:** требуется Python 3.14 или новее.")
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return 1
    ARTIFACTS.mkdir(exist_ok=True)
    junit = ARTIFACTS / "lab3-stage-a-pytest.xml"
    cov = ARTIFACTS / "lab3-stage-a-coverage.json"
    for path in (junit, cov):
        path.unlink(missing_ok=True)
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
                "--cov=lab2",
                "--cov=lab3",
                "--cov-branch",
                "--cov-report=term-missing",
                "--cov-fail-under=90",
                f"--cov-report=json:{cov}",
                f"--junitxml={junit}",
            ),
        ),
        ("Benchmark", "scripts.benchmark_lab3", ("--runs", "3")),
    ]
    outcomes = []
    for label, module, args in checks:
        print(f"\n--- {label} ---", flush=True)
        outcomes.append((label, _run(module, *args)))
    separate = (
        _run("coverage", "report", "--include=*/lab3/*", "--fail-under=90")
        if cov.exists()
        else 1
    )
    outcomes.append(("Coverage ЛР-3 отдельно", separate))
    lines.extend(
        [
            "| Проверка | Результат |",
            "|---|---|",
            *[f"| {n} | {'PASS' if c == 0 else 'FAIL'} |" for n, c in outcomes],
            "",
            "Версии инструментов:",
            "",
            *[
                f"- {n}: {_version(n)}"
                for n in ("ruff", "mypy", "pytest", "pytest-cov")
            ],
            "",
        ]
    )
    if junit.exists():
        root = ElementTree.parse(junit).getroot()
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        totals = {
            name: sum(int(s.get(name, "0")) for s in suites)
            for name in ("tests", "failures", "errors", "skipped")
        }
        passed = totals["tests"] - sum(
            totals[k] for k in ("failures", "errors", "skipped")
        )
        lines.append(
            f"- Тестов: {totals['tests']}; пройдено: {passed}; "
            f"провалов: {totals['failures']}; ошибок: {totals['errors']}; "
            f"пропущено: {totals['skipped']}."
        )
    if cov.exists():
        data = json.loads(cov.read_text(encoding="utf-8"))
        lines.append(f"- Покрытие проекта: {data['totals']['percent_covered']:.2f}%.")
        summaries = [
            v["summary"]
            for p, v in data["files"].items()
            if "lab3" in Path(p.replace("\\", "/")).parts
        ]
        total = sum(s["num_statements"] + s["num_branches"] for s in summaries)
        covered = sum(s["covered_lines"] + s["covered_branches"] for s in summaries)
        if total:
            lines.append(f"- Покрытие ЛР-3: {100 * covered / total:.2f}%.")
    ok = all(code == 0 for _, code in outcomes)
    lines.extend(
        [
            "",
            "- [Измерения](performance-results.md)",
            "",
            f"**Итог: {'PASS' if ok else 'FAIL'}**",
            "",
        ]
    )
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("Отчёт: .artifacts/reports/lab3/stage-a-test-results.md")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
