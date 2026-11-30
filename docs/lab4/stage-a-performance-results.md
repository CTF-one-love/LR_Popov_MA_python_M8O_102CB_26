# ЛР-4А — измерения надёжного конвейера

- Python: 3.14.3
- ОС: Windows-11-10.0.26200-SP0
- Заданий: 20; прогонов каждого режима: 3.
- SQLite, отдельный процесс CLI, новая БД на каждый прогон.
- У половины заданий retry временный отказ на первой попытке.
- Backoff 10 мс, jitter отключён для сопоставимости.

| Режим | Wall / resume, мс | Crash до resume, мс | Jobs/sec | Повторы | Ошибки | Отчёты |
|---|---:|---:|---:|---:|---:|---:|
| normal | 379.946 | 0.000 | 52.639 | 0 | 0 | 20 |
| retry | 596.282 | 0.000 | 33.541 | 10 | 0 | 20 |
| before-save | 373.984 | 193.180 | 53.478 | 1 | 0 | 20 |
| after-save | 284.989 | 148.324 | 70.178 | 0 | 0 | 20 |

В crash-режимах wall — полный новый процесс resume, включая запуск.
Jobs/sec — число итоговых отчётов на время измеряемого вызова, не CPU rate.
Время аварийного первого процесса приведено отдельно; строки не являются
сравнением чистой скорости анализаторов. Все режимы включают журналирование.

## Все прогоны

```json
{
  "normal": [
    {
      "wall_ms": 446.59950002096593,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 372.03900003805757,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 379.945500055328,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ],
  "retry": [
    {
      "wall_ms": 604.3558999663219,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 545.9782000398263,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 596.2822999572381,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    }
  ],
  "before-save": [
    {
      "wall_ms": 373.9840000635013,
      "initial_crash_ms": 212.51559990923852,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 379.5100999996066,
      "initial_crash_ms": 193.17989994306117,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 287.608899991028,
      "initial_crash_ms": 149.11160001065582,
      "reports": 20,
      "retries": 1,
      "errors": 0
    }
  ],
  "after-save": [
    {
      "wall_ms": 256.51040009688586,
      "initial_crash_ms": 148.3240999514237,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 284.9886999465525,
      "initial_crash_ms": 159.87660002429038,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 296.45839997101575,
      "initial_crash_ms": 140.18809993285686,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ]
}
```

**Контроль: PASS**
