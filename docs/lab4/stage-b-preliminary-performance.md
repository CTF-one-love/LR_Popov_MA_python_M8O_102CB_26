# ЛР-4 — измерения надёжного конвейера

- Python: 3.13.5
- ОС: Linux-6.18.64-x86_64-with-glibc2.41
- Заданий: 20; прогонов каждого режима: 3.
- SQLite, отдельный процесс CLI, новая БД на каждый прогон.
- У половины заданий retry временный отказ на первой попытке.
- Backoff 10 мс, jitter отключён для сопоставимости.

| Режим | Wall / resume, мс | Crash до resume, мс | Jobs/sec | Повторы | Ошибки | Отчёты |
|---|---:|---:|---:|---:|---:|---:|
| normal | 1522.065 | 0.000 | 13.140 | 0 | 0 | 20 |
| retry | 1277.793 | 0.000 | 15.652 | 10 | 0 | 20 |
| before-save | 1160.510 | 836.143 | 17.234 | 1 | 0 | 20 |
| after-save | 1094.044 | 767.643 | 18.281 | 0 | 0 | 20 |

В crash-режимах wall — полный новый процесс resume, включая запуск.
Jobs/sec — число итоговых отчётов на время измеряемого вызова, не CPU rate.
Время аварийного первого процесса приведено отдельно; строки не являются
сравнением чистой скорости анализаторов. Все режимы включают журналирование.

## Все прогоны

```json
{
  "normal": [
    {
      "wall_ms": 1522.065395000027,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 1812.5506229999928,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 1512.4948810000092,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ],
  "retry": [
    {
      "wall_ms": 1291.5310220000151,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 1277.7927909999676,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    },
    {
      "wall_ms": 1232.7976169999602,
      "initial_crash_ms": 0.0,
      "reports": 20,
      "retries": 10,
      "errors": 0
    }
  ],
  "before-save": [
    {
      "wall_ms": 1092.05319900002,
      "initial_crash_ms": 863.3992139999691,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 1177.4375229999805,
      "initial_crash_ms": 836.1426550000033,
      "reports": 20,
      "retries": 1,
      "errors": 0
    },
    {
      "wall_ms": 1160.510017999968,
      "initial_crash_ms": 831.6839180000102,
      "reports": 20,
      "retries": 1,
      "errors": 0
    }
  ],
  "after-save": [
    {
      "wall_ms": 1190.5441490000044,
      "initial_crash_ms": 767.6425330000143,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 1089.6964780000076,
      "initial_crash_ms": 819.0389220000043,
      "reports": 20,
      "retries": 0,
      "errors": 0
    },
    {
      "wall_ms": 1094.0442439999742,
      "initial_crash_ms": 759.3371699999807,
      "reports": 20,
      "retries": 0,
      "errors": 0
    }
  ]
}
```

**Контроль: PASS**
