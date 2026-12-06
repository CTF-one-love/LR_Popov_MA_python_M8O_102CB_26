"""Сборка wheel и сквозной smoke-тест вне каталога исходников."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str], cwd: Path) -> str:
    """Выполнить команду без PYTHONPATH и сохранить реальный вывод."""
    env = dict(os.environ, PYTHONUTF8="1")
    env.pop("PYTHONPATH", None)
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def smoke(
    wheel: Path,
    workspace: Path,
    *,
    preliminary: bool = False,
) -> dict[str, object]:
    """Установить только wheel в чистое окружение и проверить сценарий."""
    workspace = workspace.resolve()
    venv.EnvBuilder(with_pip=True).create(workspace / "env")
    relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    exe = workspace / "env" / relative
    python = str(exe)
    install = [python, "-m", "pip", "install", "--no-index", "--no-deps"]
    if preliminary:
        install.append("--ignore-requires-python")
    run([*install, str(wheel.resolve())], workspace)
    for name in ("lab1", "lab2", "lab3", "lab4"):
        run([python, "-m", name, "--help"], workspace)
    for name in ("lab4-release-plan.json", "lab4-release-submissions.jsonl"):
        shutil.copyfile(ROOT / "examples" / name, workspace / name)
    shutil.copyfile(ROOT / "data/assignments.json", workspace / "assignments.json")
    db = ["--db", "release.sqlite3"]

    def cli(*args: str) -> str:
        return run([python, "-m", "lab4", *args], workspace)

    result = json.loads(
        cli(
            "run",
            "--config",
            "lab4-release-plan.json",
            "--source",
            "lab4-release-submissions.jsonl",
            "--assignments",
            "assignments.json",
            "--format",
            "json",
            *db,
        )
    )
    assert result["statuses"]["succeeded"] == 3
    report_id = result["details"][1]["job_id"]
    report = json.loads(cli("report", report_id, *db))
    assert report["data"]["analyzer_id"] == "word-count"
    assert json.loads(cli("decisions", report_id, *db)) == []
    for outcome in ("needs_clarification", "no_issue"):
        cli(
            "decide",
            report_id,
            "--teacher-id",
            "teacher-demo",
            "--outcome",
            outcome,
            "--rationale",
            "Учебная ручная проверка",
            *db,
        )
    view = json.loads(
        cli(
            "student-report",
            report_id,
            "--student-id",
            "student-release",
            *db,
        )
    )
    assert [item["outcome"] for item in view["feedback"]] == [
        "needs_clarification",
        "no_issue",
    ]
    cli("backup", "backup.sqlite3", *db)
    cli("restore", "backup.sqlite3", "--db", "restored.sqlite3")
    restored = json.loads(cli("decisions", report_id, "--db", "restored.sqlite3"))
    assert len(restored) == 2
    location = run(
        [python, "-c", "import lab4; print(lab4.__file__)"],
        workspace,
    ).strip()
    assert (workspace / "env") in Path(location).resolve().parents
    return {
        "python": run([python, "--version"], workspace).strip(),
        "wheel": wheel.name,
        "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        "jobs_succeeded": 3,
        "decisions_restored": 2,
        "installed_outside_source": True,
        "preliminary": preliminary,
    }


def main() -> int:
    """Собрать пакет и проверить его без editable install."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="Проверить уже собранный wheel")
    args = parser.parse_args()
    if sys.version_info < (3, 14):  # noqa: UP036
        print("Требуется Python 3.14+.")
        return 1
    if args.wheel is None:
        target = ROOT / "dist"
        target.mkdir(exist_ok=True)
        wheel = target / "python_school-1.0.0-py3-none-any.whl"
        wheel.unlink(missing_ok=True)
        run(
            [
                sys.executable,
                "-m",
                "build",
                "--wheel",
                "--no-isolation",
                "--outdir",
                str(target),
            ],
            ROOT,
        )
    else:
        wheel = args.wheel.resolve()
    with tempfile.TemporaryDirectory(prefix="lab4-release-") as temp:
        result = smoke(wheel, Path(temp))
    output = ROOT / ".artifacts/release-verification.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
