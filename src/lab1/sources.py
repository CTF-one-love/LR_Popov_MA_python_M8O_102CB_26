"""Заменяемые источники строк сдач с явным временем жизни ресурса."""

from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Protocol


class SubmissionSource(Protocol):
    """Открыть независимый поток исходных строк на время обработки."""

    def open(self) -> AbstractContextManager[Iterator[str | bytes]]:
        """Предоставить строки и освободить ресурс при выходе из with."""
        ...


class JSONLSource:
    """Построчное чтение файла без загрузки всех сдач в память."""

    def __init__(self, path: Path) -> None:
        """Сохранить путь; файл будет открыт только при обработке."""
        self._path = path

    @contextmanager
    def open(self) -> Iterator[Iterator[str | bytes]]:
        """Закрыть файл даже при ошибке или досрочном выходе из цикла."""
        # Байтовый режим изолирует повреждённый UTF-8 в одной строке.
        with self._path.open("rb") as stream:
            yield iter(stream)


class InMemorySource:
    """Источник для тестов и небольших наборов без файловой системы."""

    def __init__(self, lines: Iterable[str | bytes]) -> None:
        """Зафиксировать строки для повторяемого чтения."""
        self._lines = tuple(lines)

    @contextmanager
    def open(self) -> Iterator[Iterator[str | bytes]]:
        """Каждое открытие начинает чтение с первой строки."""
        yield iter(self._lines)
