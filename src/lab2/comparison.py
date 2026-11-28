"""Сравнение признаков независимо от источника и интерфейса запуска."""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from heapq import nsmallest
from itertools import combinations

from lab2.models import IndexedSubmission, MatchEvidence, Method, PairReport

ANALYZER_VERSION = "1.0.0"


def eligible(left: IndexedSubmission, right: IndexedSubmission) -> bool:
    """Разрешить только разные версии разных студентов одного задания."""
    return (
        left.submission_id != right.submission_id
        and left.assignment_id == right.assignment_id
        and left.student_id != right.student_id
    )


def compare(
    left: IndexedSubmission, right: IndexedSubmission, method: Method
) -> PairReport:
    """Вычислить Жаккара и сохранить основания для ручного разбора."""
    if not eligible(left, right):
        raise ValueError("Пара не соответствует правилам сравнения.")
    if left.template_version != right.template_version:
        raise ValueError("Нельзя сравнивать разные версии конфигурации шаблона.")
    a, b = left.features(method), right.features(method)
    common = a.occurrences.keys() & b.occurrences.keys()
    union = a.occurrences.keys() | b.occurrences.keys()
    score: float | None = None
    evidence: tuple[MatchEvidence, ...] = ()
    if a.error or b.error:
        reason = "Ошибка извлечения признаков; сравнение неопределённо."
    elif not union:
        reason = "Недостаточно данных после учёта разрешённого шаблона."
    else:
        score = len(common) / len(union)
        reason = "Сходство признаков не является доказательством нарушения."
        evidence = tuple(
            MatchEvidence(a.occurrences[key], b.occurrences[key])
            for key in sorted(common)
        )
    return PairReport(
        left.submission_id,
        right.submission_id,
        left.assignment_id,
        method,
        ANALYZER_VERSION,
        left.template_version,
        score,
        len(common),
        len(union),
        reason,
        evidence,
        left.template,
        right.template,
        a.error,
        b.error,
    )


@dataclass(frozen=True, slots=True)
class VersionGroup:
    """Версии одного студента по одному заданию, вне межстуденческих пар."""

    assignment_id: str
    student_id: str
    submission_ids: tuple[str, ...]


class FeatureIndex:
    """Индекс признаков без хранения исходного корпуса."""

    def __init__(self, items: Iterable[IndexedSubmission]) -> None:
        """Сгруппировать признаки по заданию и сохранить доступ по ID."""
        self._items: dict[str, IndexedSubmission] = {}
        self._groups: dict[str, list[IndexedSubmission]] = defaultdict(list)
        for item in items:
            if item.submission_id in self._items:
                raise ValueError("Повтор ID в индексе.")
            self._items[item.submission_id] = item
            self._groups[item.assignment_id].append(item)

    def __len__(self) -> int:
        """Вернуть число уникальных сдач."""
        return len(self._items)

    def get(self, submission_id: str) -> IndexedSubmission:
        """Получить признаки конкретной версии."""
        return self._items[submission_id]

    def pairs(self, method: Method) -> Iterator[PairReport]:
        """Выдавать допустимые пары по одной, без матрицы результатов в памяти."""
        for group in self._groups.values():
            for left, right in combinations(group, 2):
                if eligible(left, right):
                    yield compare(left, right, method)

    def top_k(self, submission_id: str, method: Method, k: int) -> list[PairReport]:
        """Выдать k лучших определённых результатов, с устойчивым порядком."""
        if k < 1:
            raise ValueError("k должно быть положительным.")
        left = self.get(submission_id)

        def ranked() -> Iterator[tuple[float, str]]:
            for right in self._groups[left.assignment_id]:
                if not eligible(left, right):
                    continue
                if left.template_version != right.template_version:
                    raise ValueError(
                        "Нельзя сравнивать разные версии конфигурации шаблона."
                    )
                a, b = left.features(method), right.features(method)
                if a.error or b.error:
                    continue
                common = len(a.occurrences.keys() & b.occurrences.keys())
                union = len(a.occurrences) + len(b.occurrences) - common
                if union:
                    yield (-common / union, right.submission_id)

        # Evidence нужен только для кандидатов, попавших в итоговую выдачу.
        return [
            compare(left, self.get(sid), method) for _, sid in nsmallest(k, ranked())
        ]

    def repeated_versions(self) -> tuple[VersionGroup, ...]:
        """Показать повторные версии отдельно от межстуденческого сравнения."""
        groups: dict[tuple[str, str], list[str]] = defaultdict(list)
        for item in self._items.values():
            groups[(item.assignment_id, item.student_id)].append(item.submission_id)
        return tuple(
            VersionGroup(assignment, student, tuple(sorted(ids)))
            for (assignment, student), ids in sorted(groups.items())
            if len(ids) > 1
        )
