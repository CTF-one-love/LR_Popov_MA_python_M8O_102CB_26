"""Сводка и безопасные структурированные журналы из SQLite."""

from collections import Counter
from typing import Any

from lab4.journal import Journal
from lab4.models import Status


def summarize(journal: Journal, run_id: str) -> dict[str, Any]:
    """Считать завершённые попытки, повторы и время без исходного текста."""
    jobs = journal.jobs(run_id)
    events = journal.events(run_id)
    counts = Counter(j.status for j in jobs)
    durations = [e["duration_ms"] for e in events if e["event"] == "finished"]
    return {
        "jobs": len(jobs),
        "statuses": {s.value: counts[s] for s in Status},
        "attempts": sum(j.attempt_no for j in jobs),
        "retries": sum(max(0, j.attempt_no - 1) for j in jobs),
        "processing_ms": round(sum(durations), 3),
        "intake_errors": journal.intake_errors(run_id),
        "details": [
            {
                "job_id": j.job_id,
                "correlation_id": j.correlation_id,
                "status": j.status.value,
                "attempt_no": j.attempt_no,
                "error_code": j.error_code,
                "acknowledged": j.acknowledged,
            }
            for j in jobs
        ],
    }


def render_summary(summary: dict[str, Any]) -> str:
    """Сформировать человекочитаемый диагностический отчёт."""
    lines = ["ЛР-4 | Диагностика конвейера", f"Заданий: {summary['jobs']}"]
    lines.extend(f"{key}: {value}" for key, value in summary["statuses"].items())
    lines.extend(
        [
            f"Попыток: {summary['attempts']}; повторов: {summary['retries']}",
            f"Время обработки: {summary['processing_ms']} мс",
            f"Ошибок приёма: {len(summary['intake_errors'])}",
            "",
            "Задания:",
        ]
    )
    for item in summary["details"]:
        lines.append(
            f"{item['job_id']}  {item['status']}  "
            f"попыток={item['attempt_no']}  {item['error_code'] or '—'}"
        )
    return "\n".join(lines)
