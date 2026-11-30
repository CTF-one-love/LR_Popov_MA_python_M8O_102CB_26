# ЛР-4А. Отказы и восстановление

Траектория: Python Core. Уровень: основной. Целевая версия Python: 3.14+.
Runtime-зависимостей нет. Пакеты lab1–lab3 и прежние CLI остаются без изменений.

## Архитектура и ограничения

`lab4 run` регистрирует неизменяемый план из JSON и принятых JSONL-сдач.
Используются валидация и хеширование ЛР-1, анализаторы ЛР-1/2, адаптеры,
CancellationToken, SQLiteDatabase, реестр сдач и сериализация отчётов ЛР-3.
ЛР-4 имеет отдельный последовательный конвейер с одним владельцем исполнения
(блокировка SQLite из ЛР-3). Конкурентный `lab3 batch` остаётся доступен.
Один логический job теперь имеет много попыток. Для сохранения контрактов ЛР-3
созданы отдельные таблицы в той же схеме SQLite:

| Таблица | Ответственность |
|---|---|
| submissions (ЛР-3) | Неизменяемые сдачи, хеш, исходный payload |
| lab4_runs | run_id, отпечаток плана, политика повторов, ошибки приёма |
| lab4_jobs | job_id, correlation_id, позиция, ссылка на сдачу, снимок настроек, статус, retry_at, ack |
| lab4_attempts | PK (job_id, attempt_no), начало, окончание, исход, длительность и код |
| lab4_reports | PK/FK job_id, один канонический отчёт |
| lab4_events | Структурированные события, FK job_id, только безопасные поля |

Связи: run 1:N job; submission 1:N job; job 1:N attempt; job 1:0..1 report;
job 1:N event. Все задания плана регистрируются в одной транзакции до первого
анализа. Повтор run_id с тем же планом безопасен, с другим планом — конфликт.
Порядок входного файла и конфигурации является частью идентичности плана.
Настройки задания и версия анализатора сохраняются, resume не читает исходные файлы.
Новая версия работы требует нового submission_id, как в ЛР-1.

## Политика повторов

`max_attempts=3` включает первый запуск; initial_delay=0.5 с,
multiplier=2, max_delay=5 с, jitter_ratio=0.2 (пример CLI использует меньшие задержки).
Задержка: min(max_delay, min(max_delay, initial_delay * multiplier ** (n-1))
* (1 + jitter_ratio * (2 * sample - 1))). sample принадлежит [0,1].
В тесты инъецируются часы, ожидание и генератор sample. retry_at сохраняется в БД.

- Явные TransientError / dependency_unavailable повторяются в рамках бюджета.
- Некорректная схема отклоняется при приёме, не запускается повторно.
- Ошибка извлечения признаков Token/AST, permanent ошибка, неверный отчёт и
  неизвестная ошибка plugin не повторяются автоматически.
- Тайм-аут и отмена терминальны. Тайм-аут не доказывает отсутствие внешнего эффекта.
- SQLite-ошибка останавливает проход; при следующем запуске состояние определяет БД.
- После исчерпания попыток статус failed, код причины сохраняется, остальные jobs
  продолжают выполнение при доступном хранилище.

## Переходы и восстановление

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running
    running --> retry_wait: transient/interrupted, budget left
    retry_wait --> running: retry_at reached
    running --> failed: permanent / exhausted
    running --> timed_out
    running --> cancelled
    running --> succeeded: atomic report commit
    succeeded --> [*]: acknowledge
```

Начало попытки, её исход и соответствующие события записываются транзакционно.
Завершённая попытка не переписывается. При crash до сохранения попытка остаётся
running, resume закрывает её как failed/interrupted и использует оставшийся бюджет.
При crash после сохранения статус succeeded, отчёт и успешная попытка уже
зафиксированы одной транзакцией: resume только пишет подтверждение, без анализа.
Повторная запись идентичного отчёта — no-op; другой отчёт для успешного job
отклоняется. Проверка rollback использует настоящий SQLite-триггер.
Прерванная длительность оценивается по настенным часам и включает простой;
обычные длительности измеряются монотонными часами.

## Диагностика

Журнал сохраняется в lab4_events, команда logs экспортирует JSONL. Поля:
correlation_id, job_id, attempt_no, status, duration_ms, error_code,
analyzer_version, event, created_at, event_id. Старт и подтверждение не имеют
собственной длительности; duration_ms=null для этих событий. Сводка содержит
число заданий по статусам, число попыток/повторов, сумму длительностей и коды ошибок.
В журнале нет текста сдачи, исходного кода, свободного текста исключения или секретов.
В случае произвольного доверенного plugin, который сам пишет в stdout или внешние
файлы, гарантия сокрытия не распространяется на его собственные действия.

## Команды проверки (PowerShell из корня проекта)

```powershell
python -m lab4 run --config examples/lab4-plan.json --source data/submissions.jsonl --assignments data/assignments.json
python -m lab4 diagnostics lab4-demo
python -m lab4 logs lab4-demo
python -m lab4 resume lab4-demo
```

Пример намеренно содержит permanent failure: ожидаются 2 succeeded, 1 failed,
4 попытки, 1 повтор, код завершения 1. Для чистого сценария используйте отдельную БД:

```powershell
python -m lab4 run --config examples/lab4-plan.json --source data/submissions.jsonl --assignments data/assignments.json --db .artifacts/crash-before.sqlite3 --crash before-save
python -m lab4 resume lab4-demo --db .artifacts/crash-before.sqlite3
python -m lab4 run --config examples/lab4-plan.json --source data/submissions.jsonl --assignments data/assignments.json --db .artifacts/crash-after.sqlite3 --crash after-save
python -m lab4 resume lab4-demo --db .artifacts/crash-after.sqlite3
```

Первый crash возвращает 73, второй 74. После resume ожидается 1 изначально
запланированный permanent failure (exit 1). Для before-save у первого job будет
3 попытки (transient, interrupted, succeeded), для after-save — 2 попытки
(transient, succeeded). Повтор resume не создаёт новых событий и отчётов.
Используйте новые имена файлов БД, если ранее уже выполнен этот run_id.

```powershell
python -m pytest -q
python -m scripts.benchmark_lab4 --runs 3
python scripts/verify_lab4.py
python scripts/verify_lab4.py --publish
```

Обычная проверка пишет только `.artifacts/`; publish после PASS копирует только
новые отчёты ЛР-4А. Quality Gate проверяет SHA-256 Markdown в docs, тесты всех
пакетов, покрытие каждого пакета, линтер, формат, типы и эксперименты ЛР-1–4.
Предварительная проверка и измерения — отдельные документы; не заменяют локальный PASS.

## Известные ограничения

Локальный прототип, один владелец, последовательная обработка в lab4, план в памяти
при загрузке и локальная SQLite. Нет распределённой очереди, авторизации,
безопасного исполнения пользовательского кода или внешней модели. Анализаторы
работают с данными, а не исполняют студенческий код. Неограниченно зависший
синхронный plugin, игнорирующий токен, принудительно не останавливается.
Поддерживаются только доверенные локальные анализаторы; для внешних эффектов
понадобился бы отдельный контракт идемпотентности. Логи и БД не публикуются.
Сбой хранилища останавливает конвейер, а не гарантирует дальнейшую запись в БД.
Ручное решение преподавателя, backup/restore, сборка wheel и независимая проверка
релиза относятся к ЛР-4Б. Анализ не является выводом о нарушении.
