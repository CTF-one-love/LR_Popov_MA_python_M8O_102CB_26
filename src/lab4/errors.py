"""Классификация отказов; сообщения стороннего кода не журналируются."""

from enum import StrEnum


class ErrorCode(StrEnum):
    """Закрытый перечень безопасных диагностических кодов."""

    INVALID_CODE = "invalid_code"
    INVALID_CONFIGURATION = "invalid_configuration"
    INVALID_REPORT = "invalid_report"
    PLUGIN_ERROR = "plugin_error"
    TRANSIENT = "transient"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"
    INTERRUPTED = "interrupted"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


class PermanentError(Exception):
    """Повтор не может исправить причину отказа."""

    def __init__(self, code: ErrorCode = ErrorCode.PLUGIN_ERROR) -> None:
        """Сохранить только безопасный код."""
        super().__init__(code.value)
        self.code = code


class TransientError(Exception):
    """Явный сигнал временной недоступности безопасной операции анализа."""

    def __init__(self, code: ErrorCode = ErrorCode.TRANSIENT) -> None:
        """Разрешить повтор только для известных временных причин."""
        if code not in (ErrorCode.TRANSIENT, ErrorCode.DEPENDENCY_UNAVAILABLE):
            raise ValueError("Недопустимый transient code.")
        super().__init__(code.value)
        self.code = code
