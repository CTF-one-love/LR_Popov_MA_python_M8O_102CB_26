# Производительность ЛР-2

{'python': '3.14.3', 'os': 'Windows', 'machine': 'AMD64', 'seed': 2026, 'runs': 3, 'k': 5, 'queries': 1, 'methods': ('token', 'ast')}

Индекс: чтение JSONL, валидация и оба представления. Top-k: один запрос к готовому индексу, оба метода, k=5. Пик — Python-аллокации, не RSS. Время и память измерены отдельными прогонами.

| Записей | Этап | Медиана, мс | Пик, MiB |
|---:|---|---:|---:|
| 100 | index | 26.212 | 0.958 |
| 100 | before | 1.318 | 0.081 |
| 100 | after | 0.312 | 0.010 |
| 1000 | index | 177.906 | 10.364 |
| 1000 | before | 17.431 | 0.847 |
| 1000 | after | 2.908 | 0.011 |
| 5000 | index | 911.307 | 54.088 |
| 5000 | before | 170.816 | 4.873 |
| 5000 | after | 29.322 | 0.011 |

## Все прогоны

- 100 / index: секунды [0.03193470003316179, 0.022642199997790158, 0.02621240000007674]; байты [1005006, 1004633, 1005841].
- 100 / before: секунды [0.0016396999708376825, 0.001295599970035255, 0.001317799964454025]; байты [85008, 85008, 85008].
- 100 / after: секунды [0.0003122000489383936, 0.0005614999681711197, 0.00029880000511184335]; байты [10192, 10192, 10192].
- 1000 / index: секунды [0.17790550005156547, 0.21251529996516183, 0.17617350001819432]; байты [10863122, 10867604, 10867273].
- 1000 / before: секунды [0.01810360001400113, 0.013426499965135008, 0.01743109995732084]; байты [887728, 887728, 887728].
- 1000 / after: секунды [0.003378499997779727, 0.0019616999779827893, 0.0029076000209897757]; байты [11152, 11152, 11152].
- 5000 / index: секунды [0.9113072999753058, 1.440030099998694, 0.8107630999875255]; байты [56697823, 56717354, 56715555].
- 5000 / before: секунды [0.16624409996438771, 0.17081550002330914, 0.17317739996360615]; байты [5109536, 5109536, 5109536].
- 5000 / after: секунды [0.029321799986064434, 0.029409400012809783, 0.02404209994710982]; байты [11152, 11152, 11152].

## cProfile (1000 записей)

```text
before
         86038 function calls in 0.029 seconds

   Ordered by: cumulative time

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
        1    0.001    0.001    0.031    0.031 benchmark_similarity.py:100(before)
        2    0.002    0.001    0.031    0.015 benchmark_similarity.py:26(baseline)
     1998    0.010    0.000    0.028    0.000 comparison.py:23(compare)
    27029    0.007    0.000    0.012    0.000 comparison.py:43(<genexpr>)
    25031    0.005    0.000    0.005    0.000 <string>:2(__init__)
     1998    0.001    0.000    0.001    0.000 {built-in method builtins.sorted}
     7992    0.001    0.000    0.001    0.000 {method 'keys' of 'dict' objects}
        2    0.000    0.000    0.001    0.000 {method 'sort' of 'list' objects}
     7992    0.001    0.000    0.001    0.000 {built-in method builtins.len}
     3996    0.000    0.000    0.000    0.000 models.py:48(features)
     3998    0.000    0.000    0.000    0.000 comparison.py:14(eligible)
     1998    0.000    0.000    0.000    0.000 {method 'append' of 'list' objects}
     2002    0.000    0.000    0.000    0.000 comparison.py:92(get)
     1998    0.000    0.000    0.000    0.000 benchmark_similarity.py:36(<lambda>)
        1    0.000    0.000    0.000    0.000 {method 'disable' of '_lsprof.Profiler' objects}



after
         18452 function calls in 0.005 seconds

   Ordered by: cumulative time

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
        1    0.000    0.000    0.005    0.005 benchmark_similarity.py:103(after)
        2    0.000    0.000    0.005    0.003 comparison.py:103(top_k)
        2    0.000    0.000    0.005    0.003 heapq.py:477(nsmallest)
     2000    0.004    0.000    0.005    0.000 comparison.py:109(ranked)
     6036    0.000    0.000    0.000    0.000 {built-in method builtins.len}
     4016    0.000    0.000    0.000    0.000 models.py:48(features)
     4036    0.000    0.000    0.000    0.000 {method 'keys' of 'dict' objects}
     2010    0.000    0.000    0.000    0.000 comparison.py:14(eligible)
       10    0.000    0.000    0.000    0.000 comparison.py:23(compare)
      155    0.000    0.000    0.000    0.000 comparison.py:43(<genexpr>)
      145    0.000    0.000    0.000    0.000 <string>:2(__init__)
        1    0.000    0.000    0.000    0.000 {method 'disable' of '_lsprof.Profiler' objects}
       10    0.000    0.000    0.000    0.000 {built-in method builtins.sorted}
       10    0.000    0.000    0.000    0.000 {built-in method _heapq.heapreplace_max}
       12    0.000    0.000    0.000    0.000 comparison.py:92(get)
        2    0.000    0.000    0.000    0.000 {method 'sort' of 'list' objects}
        2    0.000    0.000    0.000    0.000 {built-in method _heapq.heapify_max}
        2    0.000    0.000    0.000    0.000 {built-in method builtins.iter}



```

Результаты before/after полностью совпали. Не измеряется полный перебор всех пар или конкурентность.
