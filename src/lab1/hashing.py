"""Устойчивый отпечаток версии работы для повторного приёма."""

import hashlib
import json
from dataclasses import asdict

from lab1.models import Submission


def submission_hash(submission: Submission) -> str:
    """Вычислить SHA-256 по согласованному каноническому представлению.

    Порядок ключей JSON и запись одного момента в разных часовых поясах
    не влияют на идентичность сдачи. Пробелы в тексте и коде значимы.
    Контракт хеша v1 не меняется без явной миграции сохранённых записей.
    """
    payload = asdict(submission)
    payload["timestamp"] = submission.timestamp.isoformat(timespec="microseconds")
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
