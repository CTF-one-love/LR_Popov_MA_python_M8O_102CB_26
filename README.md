# Лабораторная работа № 1. Приём работ и расширяемые анализаторы

**Части А и Б — приём, валидация и расширяемые анализаторы.**
Траектория Python Core, основной уровень.

## Цель

В части А я реализовал приём студенческих работ: система проверяет входные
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
синтетический каталог для части Б; отсутствие ID в нём не отменяет приём,
но приводит к отдельной ошибке анализа.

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
| `analysis_models.py` | Assignment, Context, AnalysisReport и evidence |
| `sources.py` | Контракт источника, JSONL и in-memory |
| `assignments.py` | Загрузка каталога заданий и доступ по ID |
| `analyzers/` | Protocol и конкретные анализаторы |
| `analysis.py` | Реестр фабрик и независимый сервис анализа |
| `composition.py` | Явная сборка зависимостей |
| `pipeline.py` | Совместный приём и анализ новых сдач |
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

## Часть Б: анализ принятых сдач

```powershell
.\.venv\Scripts\python.exe -m lab1 analyze data/submissions.jsonl --assignments data/assignments.json
.\.venv\Scripts\python.exe -m lab1 analyze data/invalid_submissions.jsonl --assignments data/assignments.json
.\.venv\Scripts\python.exe -m lab1 analyze data/submissions.jsonl --assignments data/assignments.json --analyzer ai-declaration
```

По умолчанию работают `length` и `template`. Команда возвращает объект с
`intake`, `reports` и `analysis_errors`. Для корректного учебного файла ожидаю
2 принятые сдачи, 1 дубликат, 4 отчёта и отсутствие ошибок анализа. Для смешанного
файла ожидаю 5 ошибок приёма и ненулевой код выхода 1. Выбор `--analyzer` можно
повторять для нескольких анализаторов; повторяющийся ID выполняется один раз.
Неизвестный анализатор или недоступный/повреждённый каталог — код выхода 2.

- `LengthAnalyzer`: непустые (после проверки пробельности) строки текста и кода,
  пояснения в `rubric_feedback`, `score: null`.
- `TemplateAnalyzer`: сравнивает строки кода без обрезки пробелов. `similarity`
  содержит число совпавших и всех непустых строк, долю (0 при пустом коде) и
  объяснение допустимости совпадений. `evidence` хранит диапазоны исходных строк
  с единицы, включая пропущенные пустые строки в нумерации.
- `AIDeclarationAnalyzer`: дополнительный анализатор для защиты; подключён
  регистрацией фабрики, запускается явно, не определяет происхождение работы.

`Context` содержит неизменяемые требования `Assignment` и интерфейс чтения
зарегистрированных сдач. Сервис анализа знает только `Analyzer` и реестр, а
не конкретные классы. Источником управляет вызывающий код через `with`.
Ошибка анализатора не отменяет приём и не препятствует следующим анализаторам.
Дубликаты не анализируются повторно; для повторного анализа можно вызвать
`AnalysisService.analyze` напрямую. Принятый код не исполняется.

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
результатов в `docs/lab1/stage-b-test-results.md`. Отчёт части А остаётся
неизменным. Порог покрытия — 90%,
это внутреннее правило проекта, а не отдельное требование задания.
Форматирование — PEP 8 (длина строки по соглашению проекта 88), docstrings —
PEP 257 и Google Style, аннотации — PEP 484, протокол — PEP 544.

- [Отчёт по части А](docs/lab1/stage-a-report.md).
- [Предварительная проверка](docs/lab1/preliminary-verification.md).
- [Проверка части А](docs/lab1/stage-a-test-results.md).
- [Отчёт по части Б](docs/lab1/stage-b-report.md).
- [Предварительные результаты части Б](docs/lab1/stage-b-preliminary-verification.md).
- [Проверка части Б перед коммитом](docs/lab1/stage-b-test-results.md).
- [Публикация в GitHub](docs/github-publication.md).
- [Использование ИИ](AI_USAGE.md).

Часть Б развивает тот же репозиторий. После локальной проверки и CI фиксирую
итоговый коммит с суффиксом `lab-1` и тег `lab-1`.


## ЛР-2. Часть А — сходство работ (Python Core)

Продолжаю тот же проект. Пакет `lab2` использует контракты ЛР-1.
Два метода: токеновые 3-граммы и нормализованные структурные признаки AST.
Корпус искусственный, разбиение фиксировано по семействам. Score — не вердикт.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m lab2 check-corpus
.\.venv\Scripts\python.exe -m lab2 top-k lab2-sum-f1-base --method token --k 3
.\.venv\Scripts\python.exe -m lab2 top-k lab2-sum-f1-base --method ast --k 3
.\.venv\Scripts\python.exe -m lab2 compare --method token --output .artifacts/lab2-token.jsonl
.\.venv\Scripts\python.exe -m lab2 compare --method ast --output .artifacts/lab2-ast.jsonl
.\.venv\Scripts\python.exe scripts/verify_lab2.py
```

`compare` не перезаписывает существующий файл: повторный запуск требует нового
имени результата. `scripts/generate_lab2_corpus.py` воспроизводит исходный корпус,
не запускайте его после ручной смены шаблона, если нужно сохранить конфигурацию.

- [Отчёт этапа А](docs/lab2/stage-a-report.md)
- [Предварительная проверка](docs/lab2/stage-a-preliminary-verification.md)
- [Локальный Quality Gate](docs/lab2/stage-a-test-results.md)

Этап Б: пороги, метрики, нагрузочные измерения, профилирование и оптимизация.


## ЛР-2. Часть Б — эксперимент качества и оптимизация (Python Core)

Корпус и разбиение этапа А сохранены. Порог выбираю на tuning, итоговые метрики
получаю на evaluation. Оптимизирую top-k: сначала ранжирование по score, затем
полный evidence только для лучших кандидатов. JSONL-экспорт не меняется.

```powershell
python scripts/evaluate_similarity.py
python scripts/benchmark_similarity.py --runs 3
python scripts/verify_lab2_b.py
```

Отчёты первой лабораторной и этапа А не перезаписываются. Сохраняю результаты
в docs/lab2, промежуточные JSON и профиль в .artifacts.

- [Отчёт этапа Б](docs/lab2/stage-b-report.md)
- [Эксперимент качества](docs/lab2/experiment-results.md)
- [Производительность](docs/lab2/performance-results.md)
- [Предварительная проверка](docs/lab2/stage-b-preliminary-verification.md)
- [Итоговый Quality Gate](docs/lab2/stage-b-test-results.md)

После локальных проверок и CI фиксирую коммит с суффиксом lab-2 и тег lab-2.
