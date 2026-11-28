"""Структурное представление AST с нормализацией имён."""

import ast
import keyword
import token
from collections import defaultdict
from collections.abc import Iterable

from lab2.features.tokens import Token
from lab2.models import Feature, Features, LineRange


def _names(tokens: Iterable[Token], excluded: set[int]) -> dict[str, str]:
    # Лексический порядок, а не порядок обхода AST (например, декораторов).
    names: dict[str, str] = {}
    for item in tokens:
        if (
            item.type == token.NAME
            and not keyword.iskeyword(item.string)
            and item.start[0] not in excluded
            and item.string not in names
        ):
            names[item.string] = f"name_{len(names) + 1}"
    return names


class _Normalize(ast.NodeTransformer):
    """Удалить целые шаблонные statements и заменить выбранные имена."""

    def __init__(self, names: dict[str, str], excluded: set[int]) -> None:
        """Сохранить соответствие имён и строки шаблона."""
        self.names = names
        self.excluded = excluded
        self.removed: set[int] = set()

    def visit(self, node: ast.AST) -> ast.AST | None:
        """Обработать узел, сохраняя его исходные координаты."""
        if isinstance(node, ast.stmt):
            start = node.lineno
            end = node.end_lineno or start
            # Декоратор относится к объявлению, хотя lineno указывает на def.
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([start, *(item.lineno for item in node.decorator_list)])
            lines = set(range(start, end + 1))
            if lines <= self.excluded:
                self.removed.update(lines)
                return None
        if isinstance(node, ast.Name):
            node.id = self.names.get(node.id, node.id)
        elif isinstance(node, ast.arg):
            node.arg = self.names.get(node.arg, node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            node.name = self.names.get(node.name, node.name)
        return self.generic_visit(node)


def _signature(node: ast.AST) -> Feature:
    # Локальная структура сохраняет тип, роли и порядок дочерних узлов,
    # а также значения литералов. Координаты не участвуют в сравнении.
    parts = [type(node).__name__]
    for field, value in ast.iter_fields(node):
        if isinstance(value, ast.AST):
            parts.append(f"{field}:{type(value).__name__}")
        elif isinstance(value, list):
            children = ",".join(
                type(item).__name__ if isinstance(item, ast.AST) else repr(item)
                for item in value
            )
            parts.append(f"{field}:[{children}]")
        else:
            parts.append(f"{field}:{value!r}")
    return tuple(parts)


def ast_features(
    code: str, tokens: Iterable[Token], excluded: set[int]
) -> tuple[Features, tuple[int, ...]]:
    """Сравнимые локальные структуры AST и реально исключённые строки."""
    try:
        tree = ast.parse(code)
    except SyntaxError, ValueError, RecursionError:
        return Features({}, "Не удалось построить AST: некорректный код."), ()
    normalizer = _Normalize(_names(tokens, excluded), excluded)
    try:
        normalizer.visit(tree)
    except RecursionError:
        return Features({}, "AST слишком глубоко вложен."), ()
    occurrences: dict[Feature, list[LineRange]] = defaultdict(list)
    for node in ast.walk(tree):
        start = getattr(node, "lineno", None)
        end = getattr(node, "end_lineno", None)
        # Без координат нельзя сформировать проверяемое evidence.
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        occurrences[_signature(node)].append(LineRange(start, end))
    return (
        Features({key: tuple(value) for key, value in occurrences.items()}),
        tuple(sorted(normalizer.removed)),
    )
