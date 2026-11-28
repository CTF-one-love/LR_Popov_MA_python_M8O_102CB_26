"""Кооперативная остановка синхронных адаптеров."""

from threading import Event, Lock
from time import monotonic

from lab3.errors import JobCancelled, JobTimedOut


class CancellationToken:
    """Дедлайн начинается при старте, а не при постановке в очередь."""

    def __init__(self, timeout_seconds: float) -> None:
        """Использовать монотонные часы, независимые от системного времени."""
        self._deadline = monotonic() + timeout_seconds
        self._event = Event()
        self._lock = Lock()
        self._cancelled_at: float | None = None

    def cancel(self) -> None:
        """Разбудить ожидающий адаптер; повторный запрос не меняет причину."""
        with self._lock:
            if self._cancelled_at is None:
                self._cancelled_at = monotonic()
                self._event.set()

    def checkpoint(self) -> None:
        """Прервать вычисление по первому наступившему событию."""
        with self._lock:
            if self._cancelled_at is not None and self._cancelled_at < self._deadline:
                raise JobCancelled()
            if monotonic() >= self._deadline:
                raise JobTimedOut()

    def wait(self, seconds: float | None = None) -> None:
        """Ожидать задержку либо бесконечный ответ, но не дольше дедлайна."""
        self.checkpoint()
        remaining = max(0.0, self._deadline - monotonic())
        self._event.wait(remaining if seconds is None else min(seconds, remaining))
        self.checkpoint()
