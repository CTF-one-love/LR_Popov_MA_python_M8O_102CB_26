"""Ручные решения преподавателя и ограниченное представление для студента."""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from lab3.models import SimilarityReport
from lab3.serialization import dump_report
from lab4.journal import Journal


class Outcome(StrEnum):
    """Исход ручного разбора; не является результатом анализатора."""

    NO_ISSUE = "no_issue"
    NEEDS_CLARIFICATION = "needs_clarification"
    POLICY_VIOLATION = "policy_violation"


@dataclass(frozen=True, slots=True)
class TeacherDecision:
    """Неизменяемое решение по одному каноническому отчёту."""

    decision_id: str
    report_id: str
    teacher_id: str
    outcome: Outcome
    rationale: str
    created_at: datetime


class DecisionRepository:
    """Добавление решений без перезаписи; анализаторы не используют этот класс."""

    def __init__(self, journal: Journal) -> None:
        """Создать дополнительную таблицу, не изменяя прежние отчёты."""
        self.journal = journal
        with journal.database.transaction(write=True) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS teacher_decisions (
                    decision_id TEXT PRIMARY KEY,
                    report_id TEXT NOT NULL REFERENCES lab4_reports(job_id),
                    teacher_id TEXT NOT NULL CHECK(length(trim(teacher_id)) > 0),
                    outcome TEXT NOT NULL CHECK(outcome IN
                        ('no_issue','needs_clarification','policy_violation')),
                    rationale TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    CHECK(outcome != 'policy_violation' OR length(trim(rationale)) > 0)
                )
            """)

    def add(
        self,
        report_id: str,
        teacher_id: str,
        outcome: Outcome,
        rationale: str,
    ) -> TeacherDecision:
        """Сохранить явно введённое решение; пустое нарушение недопустимо."""
        if not teacher_id.strip() or not isinstance(outcome, Outcome):
            raise ValueError("Некорректный преподаватель или исход.")
        if outcome == Outcome.POLICY_VIOLATION and not rationale.strip():
            raise ValueError("Требуется обоснование нарушения.")
        decision = TeacherDecision(
            uuid4().hex, report_id, teacher_id, outcome, rationale, datetime.now(UTC)
        )
        with self.journal.database.transaction(write=True) as conn:
            conn.execute(
                "INSERT INTO teacher_decisions VALUES (?,?,?,?,?,?)",
                (
                    decision.decision_id,
                    report_id,
                    teacher_id,
                    outcome,
                    rationale,
                    decision.created_at.isoformat(),
                ),
            )
        return decision

    def history(self, report_id: str) -> tuple[TeacherDecision, ...]:
        """Вернуть все решения в порядке их сохранения."""
        self.journal.report(report_id)
        with self.journal.database.transaction() as conn:
            return tuple(
                TeacherDecision(a, b, c, Outcome(d), e, datetime.fromisoformat(f))
                for a, b, c, d, e, f in conn.execute(
                    "SELECT * FROM teacher_decisions WHERE report_id=? ORDER BY rowid",
                    (report_id,),
                )
            )

    def student_view(self, report_id: str, student_id: str) -> dict[str, object]:
        """Показать собственные основания, не раскрывая чужую работу и rationale."""
        report = self.journal.report(report_id)
        record = self.journal.submissions.get(report.submission_id)
        if record is None or record.submission.student_id != student_id:
            raise ValueError("Отчёт недоступен.")
        if isinstance(report, SimilarityReport):
            pair = report.pair
            # Только диапазоны собственной работы; без идентификатора второй.
            result: object = {
                "submission_id": report.submission_id,
                "analyzer_id": report.analyzer_id,
                "analyzer_version": report.analyzer_version,
                "score": pair.score,
                "reason": pair.reason,
                "evidence": [[asdict(line) for line in e.left] for e in pair.evidence],
            }
        else:
            result = json.loads(dump_report(report))["data"]
        return {
            "report_id": report_id,
            "report": result,
            "feedback": [
                {"outcome": d.outcome.value, "created_at": d.created_at.isoformat()}
                for d in self.history(report_id)
            ],
        }
