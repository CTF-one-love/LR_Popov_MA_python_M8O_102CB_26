"""SQLite-журнал: план, логические задания, попытки, отчёты и события."""

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from lab1.analysis_models import Assignment
from lab1.hashing import submission_hash
from lab3.adapters import config_hash
from lab3.models import Report
from lab3.serialization import dump_report, dump_submission, load_report
from lab3.sqlite_repository import SQLiteDatabase, SQLiteSubmissionRepository
from lab4.errors import ErrorCode
from lab4.models import Job, JobSpec, Plan, PlannedTask, Status
from lab4.retry import RetryPolicy

_SCHEMA = """
CREATE TABLE IF NOT EXISTS lab4_runs (
    run_id TEXT PRIMARY KEY, digest TEXT NOT NULL, policy TEXT NOT NULL,
    intake_errors TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lab4_jobs (
    job_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES lab4_runs(run_id),
    position INTEGER NOT NULL, correlation_id TEXT NOT NULL UNIQUE,
    submission_id TEXT NOT NULL, submission_hash TEXT NOT NULL,
    task TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN
      ('pending','running','retry_wait','succeeded','failed','timed_out','cancelled')),
    attempt_no INTEGER NOT NULL DEFAULT 0, retry_at REAL, error_code TEXT,
    acknowledged INTEGER NOT NULL DEFAULT 0 CHECK(acknowledged IN (0,1)),
    UNIQUE(run_id, position),
    FOREIGN KEY(submission_id, submission_hash)
      REFERENCES submissions(submission_id, submission_hash)
);
CREATE TABLE IF NOT EXISTS lab4_attempts (
    job_id TEXT NOT NULL REFERENCES lab4_jobs(job_id), attempt_no INTEGER NOT NULL,
    status TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL,
    duration_ms REAL, error_code TEXT,
    PRIMARY KEY(job_id, attempt_no)
);
CREATE TABLE IF NOT EXISTS lab4_reports (
    job_id TEXT PRIMARY KEY REFERENCES lab4_jobs(job_id), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lab4_events (
    event_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES lab4_jobs(job_id),
    correlation_id TEXT NOT NULL, attempt_no INTEGER NOT NULL, status TEXT NOT NULL,
    duration_ms REAL, error_code TEXT, analyzer_version TEXT NOT NULL,
    event TEXT NOT NULL, created_at REAL NOT NULL
);
"""


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _decode_task(payload: str) -> PlannedTask:
    data = json.loads(payload)
    raw = data["assignment"]
    assignment = (
        None
        if raw is None
        else Assignment(
            raw["assignment_id"],
            raw["title"],
            tuple(raw["allowed_template_lines"]),
        )
    )
    return PlannedTask(JobSpec(**data["spec"]), assignment, data["analyzer_version"])


def _decode_job(row: sqlite3.Row) -> Job:
    return Job(
        row["job_id"],
        row["correlation_id"],
        _decode_task(row["task"]),
        Status(row["status"]),
        row["attempt_no"],
        row["retry_at"],
        row["error_code"],
        bool(row["acknowledged"]),
    )


class Journal:
    """Все изменения состояния и соответствующее событие атомарны."""

    def __init__(self, path: Path) -> None:
        """Переиспользовать транзакции, блокировку и реестр сдач ЛР-3."""
        self.database = SQLiteDatabase(path)
        self.submissions = SQLiteSubmissionRepository(self.database)
        with self.database.transaction(write=True) as conn:
            conn.executescript(_SCHEMA)

    def register(self, plan: Plan) -> bool:
        """Записать весь план до вычислений; повтор того же плана безопасен."""
        digest = config_hash(
            {
                "policy": asdict(plan.policy),
                "records": [r.submission_hash for r in plan.records],
                "tasks": [asdict(t) for t in plan.tasks],
                "intake_errors": plan.intake_errors,
            }
        )
        records = {r.submission.submission_id: r for r in plan.records}
        with self.database.transaction(write=True) as conn:
            old = conn.execute(
                "SELECT digest FROM lab4_runs WHERE run_id=?",
                (plan.run_id,),
            ).fetchone()
            if old is not None:
                if old[0] != digest:
                    raise ValueError("run_id уже связан с другим планом.")
                return False
            conn.execute(
                "INSERT INTO lab4_runs VALUES (?,?,?,?)",
                (
                    plan.run_id,
                    digest,
                    _json(asdict(plan.policy)),
                    _json(plan.intake_errors),
                ),
            )
            for record in plan.records:
                if submission_hash(record.submission) != record.submission_hash:
                    raise ValueError("Некорректный хеш сдачи.")
                key = record.submission.submission_id
                old = conn.execute(
                    "SELECT submission_hash FROM submissions WHERE submission_id=?",
                    (key,),
                ).fetchone()
                if old is None:
                    conn.execute(
                        "INSERT INTO submissions VALUES (?,?,?)",
                        (key, record.submission_hash, dump_submission(record)),
                    )
                elif old[0] != record.submission_hash:
                    raise ValueError("Конфликт неизменяемой сдачи.")
            for position, task in enumerate(plan.tasks):
                record = records[task.spec.submission_id]
                conn.execute(
                    "INSERT INTO lab4_jobs(job_id,run_id,position,correlation_id,"
                    "submission_id,submission_hash,task,status) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (
                        uuid4().hex,
                        plan.run_id,
                        position,
                        uuid4().hex,
                        record.submission.submission_id,
                        record.submission_hash,
                        _json(asdict(task)),
                        Status.PENDING,
                    ),
                )
        return True

    def policy(self, run_id: str) -> RetryPolicy:
        """Загрузить зафиксированную политику, а не текущую конфигурацию."""
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT policy FROM lab4_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return RetryPolicy(**json.loads(row[0]))

    def jobs(self, run_id: str) -> tuple[Job, ...]:
        """Стабильный порядок плана, включая завершённые задания."""
        self.policy(run_id)
        with self.database.transaction() as conn:
            conn.row_factory = sqlite3.Row
            return tuple(
                _decode_job(row)
                for row in conn.execute(
                    "SELECT * FROM lab4_jobs WHERE run_id=? ORDER BY position",
                    (run_id,),
                )
            )

    def get(self, job_id: str) -> Job:
        """Прочитать один снимок без повторной загрузки всего плана."""
        with self.database.transaction() as conn:
            return self._get(conn, job_id)

    @staticmethod
    def _get(conn: sqlite3.Connection, job_id: str) -> Job:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM lab4_jobs WHERE job_id=?",
            (job_id,),
        ).fetchone()
        if row is None:
            raise KeyError(job_id)
        return _decode_job(row)

    @staticmethod
    def _event(
        conn: sqlite3.Connection,
        job: Job,
        status: str,
        attempt: int,
        now: float,
        event: str,
        duration: float | None = None,
        code: ErrorCode | None = None,
    ) -> None:
        # Только системные идентификаторы, фиксированные статусы и коды.
        conn.execute(
            "INSERT INTO lab4_events(job_id,correlation_id,attempt_no,status,"
            "duration_ms,error_code,analyzer_version,event,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                job.job_id,
                job.correlation_id,
                attempt,
                status,
                duration,
                code,
                job.task.analyzer_version,
                event,
                now,
            ),
        )

    def start(self, job_id: str, now: float) -> int:
        """Записать начало новой попытки до вызова plugin."""
        with self.database.transaction(write=True) as conn:
            job = self._get(conn, job_id)
            if job.status not in (Status.PENDING, Status.RETRY_WAIT):
                raise ValueError("Задание не готово к запуску.")
            if job.retry_at is not None and now < job.retry_at:
                raise ValueError("Время повторной попытки ещё не наступило.")
            policy = conn.execute(
                "SELECT r.policy FROM lab4_runs r JOIN lab4_jobs j "
                "ON j.run_id=r.run_id WHERE j.job_id=?",
                (job_id,),
            ).fetchone()
            attempt = job.attempt_no + 1
            if attempt > RetryPolicy(**json.loads(policy[0])).max_attempts:
                raise ValueError("Лимит попыток исчерпан.")
            conn.execute(
                "INSERT INTO lab4_attempts(job_id,attempt_no,status,started_at) "
                "VALUES (?,?,?,?)",
                (job_id, attempt, Status.RUNNING, now),
            )
            conn.execute(
                "UPDATE lab4_jobs SET status=?,attempt_no=?,retry_at=NULL,"
                "error_code=NULL WHERE job_id=?",
                (Status.RUNNING, attempt, job_id),
            )
            self._event(conn, job, Status.RUNNING, attempt, now, "started")
        return attempt

    @staticmethod
    def _finish_attempt(
        conn: sqlite3.Connection,
        job: Job,
        status: str,
        now: float,
        duration: float,
        code: ErrorCode | None,
    ) -> None:
        count = conn.execute(
            "UPDATE lab4_attempts SET status=?,finished_at=?,duration_ms=?,"
            "error_code=? WHERE job_id=? AND attempt_no=? AND status='running'",
            (status, now, duration, code, job.job_id, job.attempt_no),
        ).rowcount
        if count != 1:
            raise ValueError("Попытка уже завершена или отсутствует.")

    def fail(
        self,
        job_id: str,
        code: ErrorCode,
        now: float,
        duration: float,
        *,
        retry_at: float | None = None,
        status: Status = Status.FAILED,
    ) -> None:
        """Закрыть одну попытку, не меняя ранее завершённую историю."""
        if status not in (Status.FAILED, Status.TIMED_OUT, Status.CANCELLED):
            raise ValueError("Некорректный итог ошибки.")
        if retry_at is not None and (
            status != Status.FAILED
            or code
            not in (
                ErrorCode.TRANSIENT,
                ErrorCode.DEPENDENCY_UNAVAILABLE,
                ErrorCode.INTERRUPTED,
            )
            or retry_at < now
        ):
            raise ValueError("Недопустимый повтор.")
        with self.database.transaction(write=True) as conn:
            job = self._get(conn, job_id)
            if job.status != Status.RUNNING:
                raise ValueError("Задание не выполняется.")
            if retry_at is not None:
                row = conn.execute(
                    "SELECT r.policy FROM lab4_runs r JOIN lab4_jobs j "
                    "ON j.run_id=r.run_id WHERE j.job_id=?",
                    (job_id,),
                ).fetchone()
                if job.attempt_no >= RetryPolicy(**json.loads(row[0])).max_attempts:
                    raise ValueError("Лимит попыток исчерпан.")
            self._finish_attempt(conn, job, status, now, duration, code)
            target = Status.RETRY_WAIT if retry_at is not None else status
            conn.execute(
                "UPDATE lab4_jobs SET status=?,retry_at=?,error_code=? WHERE job_id=?",
                (target, retry_at, code, job_id),
            )
            self._event(
                conn, job, status, job.attempt_no, now, "finished", duration, code
            )
            if retry_at is not None:
                self._event(
                    conn,
                    job,
                    target,
                    job.attempt_no,
                    now,
                    "retry_scheduled",
                    None,
                    code,
                )

    def succeed(self, job_id: str, report: Report, now: float, duration: float) -> None:
        """Канонический отчёт, итоговый статус и попытка — одна транзакция."""
        payload = dump_report(report)
        with self.database.transaction(write=True) as conn:
            job = self._get(conn, job_id)
            if (
                report.submission_id != job.task.spec.submission_id
                or report.analyzer_id != job.task.spec.analyzer
                or report.analyzer_version != job.task.analyzer_version
            ):
                raise ValueError("Отчёт не соответствует заданию.")
            if job.status == Status.SUCCEEDED:
                old = conn.execute(
                    "SELECT payload FROM lab4_reports WHERE job_id=?",
                    (job_id,),
                ).fetchone()
                if old is not None and old[0] == payload:
                    return
                raise ValueError("Канонический отчёт нельзя заменить.")
            if job.status != Status.RUNNING:
                raise ValueError("Задание не выполняется.")
            self._finish_attempt(conn, job, Status.SUCCEEDED, now, duration, None)
            conn.execute(
                "UPDATE lab4_jobs SET status='succeeded' WHERE job_id=?",
                (job_id,),
            )
            conn.execute("INSERT INTO lab4_reports VALUES (?,?)", (job_id, payload))
            self._event(
                conn, job, Status.SUCCEEDED, job.attempt_no, now, "finished", duration
            )

    def acknowledge(self, job_id: str, now: float) -> None:
        """Подтвердить уже сохранённый результат без нового вычисления."""
        with self.database.transaction(write=True) as conn:
            job = self._get(conn, job_id)
            if job.status != Status.SUCCEEDED:
                raise ValueError("Подтверждать можно только успешное задание.")
            if not job.acknowledged:
                conn.execute(
                    "UPDATE lab4_jobs SET acknowledged=1 WHERE job_id=?",
                    (job_id,),
                )
                self._event(conn, job, job.status, job.attempt_no, now, "acknowledged")

    def started_at(self, job: Job) -> float:
        """Время начала незавершённой попытки для оценки длительности crash."""
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT started_at FROM lab4_attempts WHERE job_id=? AND attempt_no=?",
                (job.job_id, job.attempt_no),
            ).fetchone()
        return float(row[0])

    def report(self, job_id: str) -> Report:
        """Вернуть сохранённый отчёт без запуска анализатора."""
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM lab4_reports WHERE job_id=?",
                (job_id,),
            ).fetchone()
        if row is None:
            raise KeyError(job_id)
        return load_report(row[0])

    def events(self, run_id: str) -> list[dict[str, Any]]:
        """Структурированные журналы без исходных данных и текста исключений."""
        self.policy(run_id)
        with self.database.transaction() as conn:
            conn.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in conn.execute(
                    "SELECT e.* FROM lab4_events e "
                    "JOIN lab4_jobs j ON e.job_id=j.job_id "
                    "WHERE j.run_id=? ORDER BY event_id",
                    (run_id,),
                )
            ]

    def intake_errors(self, run_id: str) -> list[list[int | str]]:
        """Вернуть только номера строк и безопасные коды отказов при приёме."""
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT intake_errors FROM lab4_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return cast(list[list[int | str]], json.loads(row[0]))
