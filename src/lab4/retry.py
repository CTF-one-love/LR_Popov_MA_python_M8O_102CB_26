"""Ограниченные повторы с управляемой случайностью."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Максимум попыток включает первоначальное выполнение."""

    max_attempts: int = 3
    initial_delay: float = 0.5
    multiplier: float = 2.0
    max_delay: float = 5.0
    jitter_ratio: float = 0.2

    def __post_init__(self) -> None:
        """Отвергнуть неограниченную или некорректную конфигурацию."""
        if type(self.max_attempts) is not int or not 1 <= self.max_attempts <= 20:
            raise ValueError("max_attempts: требуется целое число от 1 до 20.")
        values = (
            self.initial_delay,
            self.multiplier,
            self.max_delay,
            self.jitter_ratio,
        )
        if any(type(x) not in (int, float) or not isfinite(x) for x in values):
            raise ValueError("Параметры задержки должны быть конечными числами.")
        if not (
            0 <= self.initial_delay <= self.max_delay <= 60
            and 1 <= self.multiplier <= 10
            and 0 <= self.jitter_ratio <= 1
        ):
            raise ValueError("Недопустимая политика задержки.")

    def delay(self, attempt_no: int, sample: float) -> float:
        """Вычислить задержку после попытки; sample принадлежит [0, 1]."""
        if not 1 <= attempt_no < self.max_attempts or not 0 <= sample <= 1:
            raise ValueError("Недопустимый номер попытки или sample.")
        base = min(
            self.max_delay, self.initial_delay * self.multiplier ** (attempt_no - 1)
        )
        return min(self.max_delay, base * (1 + self.jitter_ratio * (2 * sample - 1)))
