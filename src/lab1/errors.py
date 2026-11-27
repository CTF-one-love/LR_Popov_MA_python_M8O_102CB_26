"""Ошибки, которые можно объяснить отправителю без раскрытия работы."""


class IntakeError(Exception):
    """Ожидаемая причина отказа в приёме отдельной записи."""

    code: str = "intake_error"

    def __init__(self, field: str, message: str) -> None:
        """Сохранить диагностические сведения для отчёта импорта."""
        super().__init__(message)
        self.field = field
        self.message = message


class FormatError(IntakeError):
    """Запись невозможно прочитать как однозначный JSON."""

    code = "format_error"


class SchemaError(IntakeError):
    """Данные читаются, но не удовлетворяют контракту сдачи."""

    code = "schema_error"


class SubmissionConflictError(IntakeError):
    """Идентификатор уже закреплён за другой версией работы."""

    code = "conflict"

    def __init__(self) -> None:
        """Сообщить об отказе без вывода содержимого существующей работы."""
        super().__init__(
            "submission_id",
            "Идентификатор уже занят сдачей с другим содержимым.",
        )
