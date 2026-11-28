"""Хранилище снимков состояния на время жизни исполнителя."""

from lab3.models import JobResult


class InMemoryJobRepository:
    """Доступ синхронизируется владельцем, JobExecutor."""

    def __init__(self) -> None:
        """Создать независимое хранилище."""
        self._items: dict[str, JobResult] = {}

    def add(self, result: JobResult) -> None:
        """Не заменять ранее созданное задание."""
        key = result.job.job_id
        if key in self._items:
            raise ValueError("Повтор идентификатора задания.")
        self._items[key] = result

    def get(self, job_id: str) -> JobResult:
        """Вернуть неизменяемый снимок состояния."""
        return self._items[job_id]

    def save(self, result: JobResult) -> None:
        """Сохранить состояние вместе с отчётом."""
        key = result.job.job_id
        if key not in self._items:
            raise KeyError(key)
        self._items[key] = result

    def all(self) -> tuple[JobResult, ...]:
        """Вернуть снимки в порядке постановки."""
        return tuple(self._items.values())
