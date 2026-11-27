# Публикация части А в GitHub

Сначала проверяю проект локально на Python 3.14+. Репозиторий предлагается
назвать `LR_Popov_MA_python_102CB` и сделать приватным. Создаю пустой репозиторий через
GitHub: без автоматического README, лицензии и `.gitignore`, чтобы не создавать
лишний начальный коммит.

## 1. Проверка в VS Code

Открываю корневую папку `LR_Popov_MA_python_102CB`, выбираю `.venv` (см. README) и запускаю:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe scripts/verify.py
if ($LASTEXITCODE -ne 0) { throw "Quality Gate failed" }
```

Если Ruff сообщает о форматировании, исправляю его командой
`python -m ruff format .` из выбранного окружения. Ошибки линтинга и типизации
исправляю по диагностике и повторяю проверку. В отчёте должен быть фактический PASS.

Для проверки установки в чистое окружение (после основного прогона):

```powershell
py -3.14 -m venv .artifacts/clean-env
.\.artifacts\clean-env\Scripts\python.exe -m pip install .
.\.artifacts\clean-env\Scripts\lab1.exe import data/submissions.jsonl
```

## 2. Проверка информационной безопасности

- Проверяю, что `data/` содержит только искусственные записи.
- Не включаю реальные студенческие работы, секреты, приватные URL, локальные
  настройки, `.venv`, `.artifacts`, кеши и сырые отчёты.
- `.gitignore` не является гарантией отсутствия секретов: отдельно проверяю
  весь индекс Git и содержимое файлов.
- Использую Git Credential Manager с входом через браузер или SSH, не добавляю
  токены в URL, исходники и историю команд.
- Для автора коммита при необходимости выбираю GitHub noreply email.

## 3. Первый коммит

Сначала убеждаюсь, что папка не находится в чужом Git-репозитории:

```powershell
git rev-parse --show-toplevel
```

В новой папке ожидается сообщение, что репозиторий не найден.

```powershell
git init -b main
git config user.name "YOUR_GITHUB_NAME"
git config user.email "YOUR_GITHUB_NOREPLY_EMAIL"

git add .gitignore .gitattributes .editorconfig .python-version
git add pyproject.toml README.md AI_USAGE.md
git add src tests scripts .vscode .github/workflows
git add data/submissions.jsonl data/invalid_submissions.jsonl data/assignments.json
git add docs

git status --short
git diff --cached --stat
git diff --cached
```

После ручной проверки всех файлов и успешных тестов:

```powershell
git commit -m "feat: implement submission intake and validation stage-a"
git remote add origin https://github.com/YOUR_GITHUB_NAME/LR_Popov_MA_python_102CB.git
git push -u origin main
```

GitHub Actions запустит проверки на Python 3.14. После зелёного CI можно создать
промежуточный тег, не добавляя коммитов:

```powershell
git tag -a lab-1-stage-a -m "Lab 1: stage A"
git push origin lab-1-stage-a
```

## 4. Второй коммит (после реализации Б)

Продолжаю в той же папке. Сохраняю результаты А, добавляю отчёт Б, запускаю все
старые и новые тесты. После проверки содержимого индекса:

```powershell
git commit -m "feat: implement extensible analysis pipeline lab-1"
git push origin main
```

После успешного CI итоговый тег `lab-1` отправляется на GitHub. Для ЛР-1
запланировано ровно два содержательных коммита. Теги не создают новых коммитов.
