"""Зафиксировать точные версии dev-среды без локальных путей и URL."""

import argparse
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    """Создать платформенный lock из чистого, уже проверенного окружения."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 14):  # noqa: UP036
        print("Требуется Python 3.14+.")
        return 1
    output = subprocess.check_output(
        [sys.executable, "-m", "pip", "freeze", "--all", "--exclude-editable"],
        text=True,
    )
    pins = []
    for line in output.splitlines():
        if line.startswith("python-school=="):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+", line):
            raise ValueError("Lock допускает только name==version, без URL и путей.")
        pins.append(line)
    names = {line.split("==")[0].lower().replace("_", "-") for line in pins}
    if not {"pytest", "pytest-cov", "ruff", "mypy", "build", "setuptools"} <= names:
        raise ValueError("Установите dev-зависимости в чистом окружении.")
    path = ROOT / (
        "requirements-dev.lock" if args.publish else ".artifacts/requirements-dev.lock"
    )
    path.parent.mkdir(exist_ok=True)
    header = (
        f"# Python {platform.python_version()}; "
        f"{platform.system()} {platform.machine()}"
    )
    path.write_text(
        "\n".join([header, *sorted(pins, key=str.lower), ""]),
        encoding="utf-8",
    )
    print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
