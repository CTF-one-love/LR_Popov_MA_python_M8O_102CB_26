"""Воспроизводимый эксперимент качества на фиксированных парах ЛР-2."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from lab2.cli import _index
from lab2.corpus import load_labels
from lab2.evaluation import choose_threshold, metrics, observe, outcome, review_required
from lab2.models import Method

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/lab2"


def main() -> int:
    """Сохранить метрики, пороги и основания каждого решения в JSON и Markdown."""
    index, summary = _index(DATA / "corpus.jsonl", DATA / "assignments.json")
    if summary["errors"] or summary["duplicate"]:
        raise ValueError("Некорректный учебный корпус.")
    labels = load_labels(DATA, index)
    result = {
        "protocol": "grid-0.01-max-f1-tie-high-v1",
        "files": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(DATA.glob("*"))
            if p.is_file()
        },
        "methods": {},
    }
    lines = [
        "# Эксперимент качества ЛР-2",
        "",
        "Порог: сетка 0..1 с шагом 0.01; "
        "максимум F1 на tuning, при равенстве — больший порог. "
        "Неопределённые исключаются из матрицы и учитываются отдельно. "
        "Сигнал не является вердиктом о плагиате.",
        "",
        "| Метод | Порог | TP | FP | FN | TN | Precision | Recall | F1 | Отказы |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    details = []
    tuning_lines = []
    methods: tuple[Method, ...] = ("token", "ast")
    for method in methods:
        tuning = observe(index, [p for p in labels if p.split == "tuning"], method)
        threshold = choose_threshold(tuning)
        evaluation = observe(
            index, [p for p in labels if p.split == "evaluation"], method
        )
        m = metrics(evaluation, threshold)
        tm = metrics(tuning, threshold)
        tuning_lines.append(
            f"- {method}: F1={tm.f1}, TP={tm.tp}, FP={tm.fp}, "
            f"FN={tm.fn}, TN={tm.tn}, отказы={tm.unknown_rate:.4f}."
        )
        result["methods"][method] = {
            "threshold": threshold,
            "tuning": asdict(metrics(tuning, threshold)),
            "evaluation": asdict(m),
            "pairs": [
                {
                    **asdict(row),
                    "review_required": review_required(row.report.score, threshold),
                    "outcome": outcome(row, threshold),
                }
                for row in (*tuning, *evaluation)
            ],
        }
        values = [m.precision, m.recall, m.f1, m.unknown_rate]
        formatted = " | ".join("н/д" if v is None else f"{v:.4f}" for v in values)
        lines.append(
            f"| {method} | {threshold:.2f} | {m.tp} | {m.fp} | {m.fn} | "
            f"{m.tn} | {formatted} |"
        )
        details.extend(["", f"## {method}: ошибки и шаблоны", ""])
        for row in evaluation:
            status = outcome(row, threshold)
            if status in {"FP", "FN", "undefined"} or row.label.template_only:
                r = row.report
                why = {
                    "FN": "Признаки изменены; порог не достигнут.",
                    "FP": "Общие признаки независимых решений превысили порог.",
                    "undefined": "Нет достаточных признаков или ошибка извлечения.",
                    "TN": "Сигнал не сработал для независимой пары.",
                    "TP": "Сигнал сработал для производной пары.",
                }[status]
                details.append(
                    f"- {r.left_id} / {r.right_id}: {status}, score={r.score}; "
                    f"{why} Шаблон: {r.left_template.matched_lines} / "
                    f"{r.right_template.matched_lines}."
                )
    lines.extend(["", "## Настройка (31 пара)", "", *tuning_lines])
    lines.extend(details)
    lines.extend(
        [
            "",
            "Малый синтетический корпус не представляет реальные работы. "
            "Отказы не означают отсутствие происхождения; матрица условна на "
            "определённых результатах.",
        ]
    )
    lines.extend(["", "## Отпечатки входных файлов SHA-256", ""])
    lines.extend(f"- {name}: `{digest}`" for name, digest in result["files"].items())
    artifacts = ROOT / ".artifacts"
    artifacts.mkdir(exist_ok=True)
    (artifacts / "lab2-quality.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report = "\n".join(lines) + "\n"
    report_path = artifacts / "reports/lab2/experiment-results.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
