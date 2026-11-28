# Предварительная проверка ЛР-3А

- Python 3.13.5, Linux x86_64.
- `PYTHONPATH=src pytest -q --cov=lab1 --cov=lab2 --cov=lab3 --cov-branch --cov-report=term-missing --cov-fail-under=90`
- 194 теста прошли, 0 ошибок, 0 пропусков; 165 тестов предыдущих этапов, 29 новых.
- Общее покрытие с ветвлениями: 95.91%.
- `python -m coverage report --include='*/lab3/*' --fail-under=90`: 96.28%.
- Пакетный CLI length: 2 успешных задания, 1 дубликат входной сдачи, 0 ошибок.
- Пакетный CLI slow/hang: 2 timed_out при 0.03 с, exit code 1 ожидаем.
- Benchmark: три прогона каждого режима, 0 ошибок, контроль результатов PASS.
  См. [performance-results.md](performance-results.md).
- Ruff и mypy недоступны; установить в данной среде не удалось. Python 3.14
  отсутствует. Это предварительный результат, не итоговый Quality Gate.
- Исходники собраны из архивов предыдущих этапов, а не из локального Git.
