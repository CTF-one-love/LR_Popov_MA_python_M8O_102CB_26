# Предварительная проверка ЛР-4Б

Среда: Linux, Python 3.13.5. Исходники восстановлены из архивов ЛР-1–4А.
Целевой Python 3.14+, Ruff и mypy не доступны; попытка установки инструментов
не удалась. Это не итоговый Quality Gate.

| Проверка | Фактический результат |
|---|---|
| pytest с branch coverage | 264 passed, 35.77 s |
| Новые тесты | 10 passed |
| Предыдущие тесты | 254 passed |
| Общее покрытие | 96.18% |
| lab1 | 99.09% |
| lab2 | 93.41% |
| lab3 | 95.86% |
| lab4 | 97.16% |
| 24 исторических Markdown-отчёта | SHA-256 совпали с архивами |
| Синтаксис и длина строк | Проверены 20 Python-файлов (не заменяет Ruff) |
| Сборка wheel | setuptools 82.0.1, python_school-1.0.0-py3-none-any.whl |
| Установка в отдельный venv вне исходников | PASS на Python 3.13.5 с --ignore-requires-python |
| Сквозной сценарий wheel | 3 задания, 2 решения, восстановление истории |
| Ruff / mypy / Python 3.14 | Не проверены |
| Независимый запуск другим человеком | Не выполнен |

Команда тестов:

```bash
PYTHONPATH=src python -m pytest -q --cov=lab1 --cov=lab2 --cov=lab3 --cov=lab4 \
  --cov-branch --cov-report=json:/tmp/lr4b-cov.json
```

Предварительный wheel собран напрямую через setuptools.build_meta.build_wheel.
Вызван smoke из scripts/verify_release.py с preliminary=True. Этот режим
использовался только в проверочном окружении, не в целевом Quality Gate.
SHA-256 фактически проверенного предварительного wheel:
`5ab21b75b0d4ba03f24473b98342f891606a915dad26203ba5d63ed11ef8744f`.
Этот wheel не включён в архив обновления. Целевой wheel необходимо собрать заново.

Измерения повторены на той же методике ЛР-4А; см.
[предварительные измерения](stage-b-preliminary-performance.md).
