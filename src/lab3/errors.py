"""Ошибки постановки и кооперативной остановки."""

from concurrent.futures import CancelledError


class QueueFullError(RuntimeError):
    """Задание не принято: очередь ожидающих заполнена."""


class ExecutorClosedError(RuntimeError):
    """Исполнитель больше не принимает задания."""


class JobCancelled(CancelledError):
    """Адаптер подтвердил запрос отмены."""


class JobTimedOut(TimeoutError):
    """Истёк срок выполнения задания."""
