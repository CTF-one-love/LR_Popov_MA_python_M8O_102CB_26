"""Контракты признаков и объяснимых результатов сравнения."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Method = Literal["token", "ast"]
Feature = tuple[str, ...]


@dataclass(frozen=True, slots=True, order=True)
class LineRange:
    """Диапазон строк исходного кода, включая обе границы."""

    start_line: int
    end_line: int


@dataclass(frozen=True, slots=True)
class Features:
    """Уникальные признаки, их вхождения и возможная ошибка извлечения."""

    occurrences: Mapping[Feature, tuple[LineRange, ...]]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class TemplateInfo:
    """Строки разрешённого шаблона, обнаруженные в работе."""

    matched_lines: tuple[int, ...]
    ast_excluded_lines: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class IndexedSubmission:
    """Минимальные сведения о принятой версии и извлечённых признаках."""

    submission_id: str
    student_id: str
    assignment_id: str
    submission_hash: str
    template_version: str
    template: TemplateInfo
    token: Features
    ast: Features

    def features(self, method: Method) -> Features:
        """Выбрать представление для указанного метода."""
        return self.token if method == "token" else self.ast


@dataclass(frozen=True, slots=True)
class MatchEvidence:
    """Вхождения общего признака в обеих работах."""

    left: tuple[LineRange, ...]
    right: tuple[LineRange, ...]


@dataclass(frozen=True, slots=True)
class PairReport:
    """Сигнал сходства, не являющийся решением о нарушении."""

    left_id: str
    right_id: str
    assignment_id: str
    method: Method
    analyzer_version: str
    template_version: str
    score: float | None
    intersection_size: int
    union_size: int
    reason: str
    evidence: tuple[MatchEvidence, ...]
    left_template: TemplateInfo
    right_template: TemplateInfo
    left_error: str | None
    right_error: str | None


@dataclass(frozen=True, slots=True)
class RecordError:
    """Ошибка приёма отдельной строки, не останавливающая конвейер."""

    line: int
    code: str
    field: str
    message: str
