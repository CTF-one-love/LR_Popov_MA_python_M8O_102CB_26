"""SQLite: отдельное соединение на операцию, транзакционная запись результата."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from lab1.errors import SubmissionConflictError
from lab1.hashing import submission_hash
from lab1.models import StoredSubmission
from lab3.models import JobResult
from lab3.repository import (
    IdempotencyConflictError,
    interrupted,
    validate_result,
    validate_transition,
)
from lab3.serialization import (
    dump_job,
    dump_report,
    dump_submission,
    load_job,
    load_report,
    load_submission,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    submission_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE(submission_id, submission_hash)
);
CREATE TABLE IF NOT EXISTS analysis_jobs (
    job_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL,
    submission_hash TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    status TEXT NOT NULL CHECK (status IN
        ('pending','running','succeeded','failed','timed_out','cancelled')),
    payload TEXT NOT NULL,
    FOREIGN KEY (submission_id, submission_hash)
        REFERENCES submissions(submission_id, submission_hash)
);
CREATE TABLE IF NOT EXISTS analysis_reports (
    job_id TEXT PRIMARY KEY REFERENCES analysis_jobs(job_id),
    payload TEXT NOT NULL
);
"""
_SELECT = """SELECT j.payload, r.payload FROM analysis_jobs j
LEFT JOIN analysis_reports r ON r.job_id = j.job_id"""


class SQLiteDatabase:
    """Файл БД и фабрика короткоживущих транзакций."""

    def __init__(self, path: Path) -> None:
        """Создать схему; соединения не передаются между потоками."""
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as connection:
            connection.executescript(_SCHEMA)

    @contextmanager
    def transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        """Commit при успехе, rollback при исключении, закрытие всегда."""
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield connection
        finally:
            connection.close()

    @contextmanager
    def execution_guard(self) -> Iterator[None]:
        """Не восстанавливать задания другого работающего CLI-процесса."""
        # Отдельный файл: блокировка владельца не мешает транзакциям worker.
        connection = sqlite3.connect(str(self.path) + ".lock", timeout=0)
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield
        finally:
            connection.close()


class SQLiteSubmissionRepository:
    """Реализация контракта приёма ЛР-1 без изменения исходной версии."""

    def __init__(self, database: SQLiteDatabase) -> None:
        """Использовать общую БД сдач и заданий."""
        self._db = database

    def get(self, submission_id: str) -> StoredSubmission | None:
        """Прочитать принятую сдачу либо None."""
        with self._db.transaction() as connection:
            row = connection.execute(
                "SELECT payload, submission_hash FROM submissions "
                "WHERE submission_id=?",
                (submission_id,),
            ).fetchone()
        return None if row is None else load_submission(*row)

    def add(self, record: StoredSubmission) -> None:
        """INSERT без UPDATE: ранее принятую версию нельзя заменить."""
        if submission_hash(record.submission) != record.submission_hash:
            raise ValueError("Некорректный хеш сдачи.")
        try:
            with self._db.transaction(write=True) as connection:
                connection.execute(
                    "INSERT INTO submissions VALUES (?, ?, ?)",
                    (
                        record.submission.submission_id,
                        record.submission_hash,
                        dump_submission(record),
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise SubmissionConflictError() from exc


class SQLiteJobRepository:
    """Тот же контракт заданий, что и in-memory, с постоянным хранением."""

    def __init__(self, database: SQLiteDatabase) -> None:
        """Использовать общую схему SQLite."""
        self._db = database

    @staticmethod
    def _decode(row: tuple[str, str | None]) -> JobResult:
        job, report = row
        result = JobResult(
            load_job(job), None if report is None else load_report(report)
        )
        validate_result(result)
        return result

    def _get(self, connection: sqlite3.Connection, job_id: str) -> JobResult:
        row = connection.execute(_SELECT + " WHERE j.job_id=?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._decode(row)

    def get(self, job_id: str) -> JobResult:
        """Прочитать согласованный снимок в одной транзакции."""
        with self._db.transaction() as connection:
            return self._get(connection, job_id)

    def all(self) -> tuple[JobResult, ...]:
        """Прочитать историю в порядке вставки."""
        with self._db.transaction() as connection:
            return tuple(
                self._decode(row)
                for row in connection.execute(_SELECT + " ORDER BY j.rowid")
            )

    def find_key(self, key: str) -> JobResult | None:
        """Найти сохранённый ключ независимо от перезапуска."""
        with self._db.transaction() as connection:
            row = connection.execute(
                _SELECT + " WHERE j.idempotency_key=?",
                (key,),
            ).fetchone()
            return None if row is None else self._decode(row)

    def add(self, result: JobResult) -> None:
        """Вставить задание; уникальный ключ и FK защищают историю."""
        validate_result(result)
        job = result.job
        with self._db.transaction(write=True) as connection:
            if connection.execute(
                "SELECT 1 FROM analysis_jobs WHERE job_id=?",
                (job.job_id,),
            ).fetchone():
                raise ValueError("Повтор идентификатора задания.")
            if (
                job.idempotency_key is not None
                and connection.execute(
                    "SELECT 1 FROM analysis_jobs WHERE idempotency_key=?",
                    (job.idempotency_key,),
                ).fetchone()
            ):
                raise IdempotencyConflictError("Ключ уже существует.")
            connection.execute(
                "INSERT INTO analysis_jobs VALUES (?, ?, ?, ?, ?, ?)",
                (
                    job.job_id,
                    job.submission_id,
                    job.submission_hash,
                    job.idempotency_key,
                    job.status.value,
                    dump_job(job),
                ),
            )
            self._insert_report(connection, result)

    @staticmethod
    def _insert_report(connection: sqlite3.Connection, result: JobResult) -> None:
        if result.report is not None:
            connection.execute(
                "INSERT INTO analysis_reports VALUES (?, ?)",
                (result.job.job_id, dump_report(result.report)),
            )

    def _save(self, connection: sqlite3.Connection, result: JobResult) -> None:
        job = result.job
        validate_transition(self._get(connection, job.job_id), result)
        # Обе записи входят в одну транзакцию; сбой INSERT отменит UPDATE.
        connection.execute(
            "UPDATE analysis_jobs SET status=?, payload=? WHERE job_id=?",
            (job.status.value, dump_job(job), job.job_id),
        )
        self._insert_report(connection, result)

    def save(self, result: JobResult) -> None:
        """Атомарно сохранить состояние и отчёт."""
        with self._db.transaction(write=True) as connection:
            self._save(connection, result)

    def recover(self) -> int:
        """Атомарно пометить все прерванные попытки failed/interrupted."""
        with self._db.transaction(write=True) as connection:
            rows = connection.execute(
                _SELECT + " WHERE j.status IN ('pending','running')"
            ).fetchall()
            for row in rows:
                self._save(connection, interrupted(self._decode(row).job))
            return len(rows)
