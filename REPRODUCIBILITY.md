# Воспроизводимость релиза 1.0

## Чистое окружение разработки (PowerShell)

Из корня репозитория после получения исходников:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pip check
python scripts/verify_lab4_b.py
```

Для фиксации версий после PASS в чистом окружении:

```powershell
python scripts/lock_environment.py --publish
```

Включите фактически полученный `requirements-dev.lock` в коммит. Это точные
версии для использованной ОС/архитектуры и Python, не универсальный lock для
других платформ. На той же платформе в новом venv:

```powershell
python -m pip install -r requirements-dev.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
python scripts/verify_lab4_b.py
```

До формирования lock диапазоны зависимостей берутся из pyproject.toml.
Доступ к индексам пакетов нужен для установки dev-инструментов, но сам wheel
и запуск приложения не требуют сети. Для строгого офлайн dev-воспроизведения
потребуется отдельно сохранить wheelhouse этих версий.

## Проверка исторических этапов

| Тег | Скрипт проверки |
|---|---|
| lab-1-stage-a | scripts/verify.py |
| lab-1 | scripts/verify.py |
| lab-2-stage-a | scripts/verify_lab2.py |
| lab-2 | scripts/verify_lab2_b.py |
| lab-3-stage-a | scripts/verify_lab3.py |
| lab-3 | scripts/verify_lab3_b.py |
| lab-4-stage-a | scripts/verify_lab4.py |
| lab-4 / release-1.0 | scripts/verify_lab4_b.py |

Пример (наличие тегов проверяется в Git):

```powershell
git fetch --tags
git worktree add --detach ../check-lab2 lab-2
Set-Location ../check-lab2
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe scripts/verify_lab2_b.py
```

Исторические скрипты могут менять отчёты только в отдельной копии. Не переносить
их изменения в main. В текущей версии обычный Quality Gate пишет в `.artifacts/`.
Показатели времени и памяти могут отличаться; проверяются методика, входные данные,
функциональные результаты и соблюдение инвариантов.

## Wheel и независимый запуск

```powershell
python scripts/verify_release.py
```

Скрипт собирает wheel, создаёт временный каталог за пределами исходников и
устанавливает wheel в новое окружение без editable install. Проверяет четыре
CLI, новый plugin, отсутствие автоматических решений, ручной разбор и backup.
Результат и SHA-256 wheel — `.artifacts/release-verification.json`.

Другой студент или преподаватель должен независимо выполнить README или
эту инструкцию. Заполнить [протокол](docs/lab4/independent-verification.md)
реальными командами и результатами, не выдавая собственный запуск за внешний.
