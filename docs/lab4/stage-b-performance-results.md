# ЛР-4 — измерения надёжного конвейера

- Python: 3.14.3
- ОС: Windows-11-10.0.26300-SP0
- Заданий: 20; прогонов каждого режима: 3.
- SQLite, отдельный процесс CLI, новая БД на каждый прогон.
- У половины заданий retry временный отказ на первой попытке.
- Backoff 10 мс, jitter отключён для сопоставимости.

| Режим | Wall / resume, мс | Crash до resume, мс | Jobs/sec | Повторы | Ошибки | Отчёты |
|---|---:|---:|---:|---:|---:|---:|
| normal | 349.144 | 0.000 | 57.283 | 0 | 0 | 20 |
| retry | 577.199 | 0.000 | 34.650 | 10 | 0 | 20 |
| before-save | 382.128 | 217.754 | 52.338 | 1 | 0 | 20 |
| after-save | 408.265 | 237.656 | 48.988 | 0 | 0 | 20 |

В crash-режимах wall — полный новый процесс resume, включая запуск.
Jobs/sec — число итоговых отчётов на время измеряемого вызова, не CPU rate.
Время аварийного первого процесса приведено отдельно; строки не являются
сравнением чистой скорости анализаторов. Все режимы включают журналирование.

## Все прогоны

```json
{
  "normal": [
    {
      "wall_ms": 462.41710003232583,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 349.14439998101443,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 289.3586000427604,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ],
  "retry": [
    {
      "wall_ms": 528.1066000461578,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 598.9531999803148,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 577.1994000533596,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    }
  ],
  "before-save": [
    {
      "wall_ms": 354.4058000552468,
      "initial_crash_ms": 240.7771999714896,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 382.12809996912256,
      "initial_crash_ms": 217.75399998296052,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 445.4025999875739,
      "initial_crash_ms": 202.9086000402458,
      "reports": 20,
      "retries": 1,
      "errors": 0
    }
  ],
  "after-save": [
    {
      "wall_ms": 450.2580999978818,
      "initial_crash_ms": 237.65550000825897,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 408.26459997333586,
      "initial_crash_ms": 248.61130001954734,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 328.6499999812804,
      "initial_crash_ms": 206.7510000197217,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ]
}
```

**Контроль: PASS**
