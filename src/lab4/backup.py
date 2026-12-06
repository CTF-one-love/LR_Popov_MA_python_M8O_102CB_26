"""Согласованная копия SQLite; восстановление только в новый файл."""

import sqlite3
from contextlib import closing
from pathlib import Path


def _check(conn: sqlite3.Connection) -> None:
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Нарушена целостность SQLite.")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("Нарушены внешние ключи SQLite.")
    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if not {"submissions", "lab4_jobs", "lab4_reports"} <= tables:
        raise ValueError("Неизвестная схема базы.")


def copy_database(source: Path, destination: Path) -> None:
    """Скопировать проверенную БД через SQLite Backup API, не затирая файлы."""
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file() or source == destination:
        raise ValueError("Требуются существующий источник и новый файл назначения.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Эксклюзивное создание: никогда не перезаписывать рабочую БД.
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                _check(dst)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
