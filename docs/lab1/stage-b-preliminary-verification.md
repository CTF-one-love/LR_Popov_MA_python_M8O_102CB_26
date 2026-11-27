# Предварительная проверка части Б

Среда: Linux, Python 3.13.5, pytest 9.0.2, pytest-cov 7.0.0, coverage 7.13.3.
Запуск из исходников через PYTHONPATH=src, поскольку установка пакета требует
Python 3.14+. Проверки на целевой версии не подменяются этим прогоном.

```bash
PYTHONPATH=src python -m pytest -q --cov=lab1 --cov-branch --cov-report=term-missing
PYTHONPATH=src python scripts/benchmark.py
PYTHONPATH=src python -m lab1 analyze data/submissions.jsonl --assignments data/assignments.json
```

| Проверка | Фактический результат |
|---|---|
| pytest | 109 passed; 71 прежний и 38 новых тестов |
| Покрытие строк и ветвлений | 99.09% |
| CLI analyze | 2 accepted, 1 duplicate, 4 отчёта, 0 ошибок |
| Python 3.14+, Ruff, mypy | Не проверены; необходим целевой прогон |
| GitHub Actions и чистая установка на Python 3.14+ | Не проверены |

Benchmark: 1000 сдач, пять прогонов, медианы (мс):

| Операция | Время |
|---|---:|
| Новые сдачи | 23.976 |
| Дубликаты | 23.565 |
| LengthAnalyzer | 4.107 |
| TemplateAnalyzer | 6.632 |

Измерение анализа включает построение отчёта и вызов через реестр, без чтения
файлов и JSON-сериализации. Это результаты предварительного окружения, не
результаты пользователя и не подтверждение успешного итогового Quality Gate.
