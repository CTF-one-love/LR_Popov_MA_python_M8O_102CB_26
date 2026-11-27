# Лабораторная работа № 1. Приём работ и расширяемые анализаторы

**Часть А — приём и валидация.** Траектория Python Core, основной уровень.

## Цель

В этой части я реализую приём студенческих работ: система проверяет входные
данные, регистрирует новые версии, распознаёт повторные отправки и отклоняет
конфликты идентификаторов. Ошибка одной строки не отменяет обработку остальных.
Код сдачи хранится как текст и не исполняется.

## Установка и запуск

Требуется **Python 3.14 или новее**, Git и VS Code. Для приложения достаточно
стандартной библиотеки; инструменты разработки устанавливаются отдельно.

Открываю в VS Code корневую папку `LR_Popov_MA_python_102CB`.
Исходники всех этапов развиваются в одном репозитории; отдельные копии
`LR_1_stage_A` и `LR_1_stage_B` не создаю. История этапов хранится в Git.

В PowerShell, из корня проекта:

```powershell
py -3.14 --version
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

В VS Code: `Ctrl+Shift+P` → `Python: Select Interpreter` → `.venv/Scripts/python.exe`.
Рекомендуемые расширения указаны в `.vscode/extensions.json`. Активация venv не обязательна.

```powershell
.\.venv\Scripts\python.exe -m lab1 import data/submissions.jsonl
.\.venv\Scripts\python.exe -m lab1 import data/invalid_submissions.jsonl
```

Первый файл даёт `accepted: 2`, `duplicate: 1`, `errors: []`.
Второй — 2 новых сдачи, 1 дубликат и 5 ошибок со строками 2–6.
Коды выхода: 0 — все записи приняты или повторены; 1 — есть отклонённые строки;
2 — файл недоступен либо неверно задана команда. Код 1 для второго примера ожидаем.
Каждый запуск CLI создаёт новое хранилище в памяти. Дубликаты и конфликты
обнаруживаются в пределах одного хранилища, не между разными процессами.

## Контракт входной записи

```json
{
  "submission_id": "demo-001",
  "student_id": "student-demo",
  "assignment_id": "lab-1",
  "timestamp": "2026-01-01T09:00:00Z",
  "text": "Учебный пример.\n",
  "code": "print('demo')\n",
  "ai_declaration": {"used": false, "details": ""}
}
```

Все поля обязательны, дополнительные поля запрещены. Идентификаторы — непустые
строки; текст и код — строки, которые не обрезаются. Время должно содержать дату,
секунды и явный часовой пояс (`Z` или `±HH:MM`); дробная часть — до 6 цифр.
Декларация проверяется структурно: `used` — bool, `details` — строка.
Пустое пояснение при `used=true` на этом этапе допустимо, поскольку его полнота
проверяется отдельным анализатором в части Б.

**Допущение:** общая памятка с точной схемой и исходные датасеты не предоставлены.
Поля и учебные данные в этом проекте согласованы с доступным заданием, но не
претендуют на точное соответствие отсутствующей памятке. `assignments.json` —
синтетический каталог для части Б; наличие ID в каталоге сейчас не проверяется.

## Организация решения

| Модуль | Ответственность |
|---|---|
| `models.py` | Неизменяемые версии работ и результаты приёма |
| `errors.py` | Ошибки формата, схемы, конфликта |
| `parser.py` | Разбор одной записи JSON |
| `validation.py` | Проверка и создание модели |
| `hashing.py` | Стабильный SHA-256 |
| `repository.py` | Контракт хранения и реализация в памяти |
| `intake.py` | Правила регистрации |
| `importer.py` | Построчный импорт, отчёт и управление файлом |
| `cli.py` | Командный интерфейс |

Пример прямого вызова (та же валидация, что и при CLI):

```python
from lab1.intake import SubmissionService
from lab1.repository import InMemorySubmissionRepository

service = SubmissionService(InMemorySubmissionRepository())
result = service.accept(
    {
        "submission_id": "demo-001",
        "student_id": "student-demo",
        "assignment_id": "lab-1",
        "timestamp": "2026-01-01T09:00:00Z",
        "text": "Пример",
        "code": "print('demo')",
        "ai_declaration": {"used": False, "details": ""},
    }
)
print(result.status)
```

## Проверки

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
.\.venv\Scripts\python.exe scripts/benchmark.py
.\.venv\Scripts\python.exe scripts/verify.py
```

Последняя команда выполняет полный Quality Gate и записывает сводку фактических
результатов в `docs/lab1/stage-a-test-results.md`. Порог покрытия — 90%,
это внутреннее правило проекта, а не отдельное требование задания.
Форматирование — PEP 8 (длина строки по соглашению проекта 88), docstrings —
PEP 257 и Google Style, аннотации — PEP 484, протокол — PEP 544.

- [Отчёт по части А](docs/lab1/stage-a-report.md).
- [Предварительная проверка](docs/lab1/preliminary-verification.md).
- [Проверка перед коммитом](docs/lab1/stage-a-test-results.md).
- [Публикация в GitHub](docs/github-publication.md).
- [Использование ИИ](AI_USAGE.md).

Часть Б будет добавлена в тот же репозиторий после проверки и фиксации части А.
