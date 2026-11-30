# ЛР-4А — измерения надёжного конвейера

- Python: 3.13.5
- ОС: Linux-6.18.57-x86_64-with-glibc2.41
- Заданий: 20; прогонов каждого режима: 3.
- SQLite, отдельный процесс CLI, новая БД на каждый прогон.
- У половины заданий retry временный отказ на первой попытке.
- Backoff 10 мс, jitter отключён для сопоставимости.

| Режим | Wall / resume, мс | Crash до resume, мс | Jobs/sec | Повторы | Ошибки | Отчёты |
|---|---:|---:|---:|---:|---:|---:|
| normal | 1052.032 | 0.000 | 19.011 | 0 | 0 | 20 |
| retry | 1113.472 | 0.000 | 17.962 | 10 | 0 | 20 |
| before-save | 905.446 | 614.536 | 22.089 | 1 | 0 | 20 |
| after-save | 976.744 | 628.812 | 20.476 | 0 | 0 | 20 |

В crash-режимах wall — полный новый процесс resume, включая запуск.
Jobs/sec — число итоговых отчётов на время измеряемого вызова, не CPU rate.
Время аварийного первого процесса приведено отдельно; строки не являются
сравнением чистой скорости анализаторов. Все режимы включают журналирование.

## Все прогоны

```json
{
  "normal": [
    {
      "wall_ms": 1312.2176189999664,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 1052.03248600003,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 941.3487730000156,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ],
  "retry": [
    {
      "wall_ms": 1179.9821420000285,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 1113.4723389999976,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 1029.6334160000242,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    }
  ],
  "before-save": [
    {
      "wall_ms": 1035.621481000021,
      "initial_crash_ms": 626.4372009999875,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 905.4461040000206,
      "initial_crash_ms": 600.3522799999814,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 866.2247579999871,
      "initial_crash_ms": 614.5362039999895,
      "reports": 20,
      "retries": 1,
      "errors": 0
    }
  ],
  "after-save": [
    {
      "wall_ms": 1060.501056000021,
      "initial_crash_ms": 628.8121460000298,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 976.744057000019,
      "initial_crash_ms": 622.9277139999567,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 895.828994999988,
      "initial_crash_ms": 629.967658000055,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ]
}
```

**Контроль: PASS**
