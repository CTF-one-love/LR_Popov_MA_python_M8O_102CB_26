"""Токеновый baseline: множества последовательностей из трёх токенов."""

import io
import token
import tokenize
from collections import defaultdict
from collections.abc import Iterable

from lab2.models import Feature, Features, LineRange

Token = tokenize.TokenInfo
_IGNORED = {
    token.ENDMARKER,
    token.INDENT,
    token.DEDENT,
    token.NEWLINE,
    tokenize.NL,
    tokenize.COMMENT,
    tokenize.ENCODING,
}


def read_tokens(code: str) -> tuple[Token, ...]:
    """Прочитать значимые токены с исходными координатами."""
    result = tuple(
        item
        for item in tokenize.generate_tokens(io.StringIO(code).readline)
        if item.type not in _IGNORED
    )
    if any(
        item.type == token.ERRORTOKEN
        or (item.type == token.OP and item.string not in token.EXACT_TOKEN_TYPES)
        for item in result
    ):
        raise tokenize.TokenError("Некорректный токен", (0, 0))
    return result


def token_features(tokens: Iterable[Token], excluded: set[int]) -> Features:
    """Построить 3-граммы, не склеивая токены через строки шаблона."""
    occurrences: dict[Feature, list[LineRange]] = defaultdict(list)
    window: list[Token] = []
    previous_end = 0
    for item in tokens:
        start, end = item.start[0], item.end[0]
        if any(line in excluded for line in range(previous_end + 1, start)):
            window.clear()
        previous_end = end
        if any(line in excluded for line in range(start, end + 1)):
            window.clear()
            continue
        window.append(item)
        if len(window) == 3:
            # Тип различает, например, имя и строковый литерал.
            feature = tuple(f"{part.type}:{part.string}" for part in window)
            occurrences[feature].append(LineRange(window[0].start[0], end))
            window.pop(0)
    return Features({key: tuple(value) for key, value in occurrences.items()})
