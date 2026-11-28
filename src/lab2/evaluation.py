"""Оценка учебного отношения происхождения, не классификация плагиата."""

from collections.abc import Sequence
from dataclasses import dataclass

from lab2.comparison import FeatureIndex, compare
from lab2.corpus import LabeledPair
from lab2.models import Method, PairReport


@dataclass(frozen=True, slots=True)
class Observation:
    """Размеченная пара и неизменённый отчёт анализатора."""

    label: LabeledPair
    report: PairReport


@dataclass(frozen=True, slots=True)
class Metrics:
    """Матрица определённых результатов и отдельный учёт отказов."""

    tp: int
    fp: int
    fn: int
    tn: int
    unknown_positive: int
    unknown_negative: int
    precision: float | None
    recall: float | None
    f1: float | None
    unknown_rate: float


def review_required(score: float | None, threshold: float) -> bool | None:
    """Вернуть сигнал ручного разбора или неопределённость."""
    if not 0 <= threshold <= 1:
        raise ValueError("Порог должен находиться в диапазоне [0, 1].")
    return None if score is None else score >= threshold


def _ratio(n: int, d: int) -> float | None:
    return n / d if d else None


def metrics(rows: Sequence[Observation], threshold: float) -> Metrics:
    """Не считать неопределённый результат отрицательным автоматически."""
    if not rows:
        raise ValueError("Набор пар пуст.")
    tp = fp = fn = tn = up = un = 0
    for row in rows:
        signal = review_required(row.report.score, threshold)
        actual = row.label.derivation_relation
        if signal is None:
            up += int(actual)
            un += int(not actual)
        elif signal:
            tp += int(actual)
            fp += int(not actual)
        else:
            fn += int(actual)
            tn += int(not actual)
    return Metrics(
        tp,
        fp,
        fn,
        tn,
        up,
        un,
        _ratio(tp, tp + fp),
        _ratio(tp, tp + fn),
        _ratio(2 * tp, 2 * tp + fp + fn),
        (up + un) / len(rows),
    )


def choose_threshold(rows: Sequence[Observation]) -> float:
    """Максимизировать F1 на настройке; при равенстве выбрать больший порог."""
    if not rows or any(row.label.split != "tuning" for row in rows):
        raise ValueError("Порог выбирается только на наборе настройки.")
    candidates = {i / 100 for i in range(101)}

    def rank(threshold: float) -> tuple[float, float]:
        result = metrics(rows, threshold)
        return result.f1 if result.f1 is not None else -1.0, threshold

    return max(candidates, key=rank)


def observe(
    index: FeatureIndex, labels: Sequence[LabeledPair], method: Method
) -> tuple[Observation, ...]:
    """Сравнить ровно размеченные пары одним методом."""
    return tuple(
        Observation(
            label, compare(index.get(label.left_id), index.get(label.right_id), method)
        )
        for label in labels
    )


def outcome(row: Observation, threshold: float) -> str:
    """Различать ошибки, правильные ответы и отказ от решения."""
    signal = review_required(row.report.score, threshold)
    if signal is None:
        return "undefined"
    if signal:
        return "TP" if row.label.derivation_relation else "FP"
    return "FN" if row.label.derivation_relation else "TN"
