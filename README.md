# skebot

Локальный AI-агент для генерации Lua-биндингов. Принимает задачу на естественном языке, строит формальный контракт, генерирует Lua-код, запускает тесты и итеративно исправляет ошибки — всё локально, без внешних сервисов.

## Содержание

- [Архитектура](#архитектура)
- [Режимы запуска](#режимы-запуска)
- [Режим 1 — skebot-launcher](#режим-1--skebot-launcher)
- [Режим 2 — Pure Docker](#режим-2--pure-docker)
- [Настройка GPU](#настройка-gpu)
- [CPU-only режим](#cpu-only-режим)
- [Смена модели](#смена-модели)
- [Переменные окружения](#переменные-окружения)
- [API](#api)
- [Структура проекта](#структура-проекта)

---

## Архитектура

```
Браузер (Frontend)
  │  http://localhost:3000
  ▼
┌──────────────────────┐         ┌────────────────────────┐
│ Backend Orchestrator │────────▶│  Ollama  :11434        │
│   FastAPI :8000      │         │  (локальная или в      │
└──────────┬───────────┘         │   контейнере)          │
           │ http://executor:8001└────────────────────────┘
           ▼
┌──────────────────────┐
│  Executor Service    │  lua5.5 subprocess, luac, luacheck
│   FastAPI :8001      │
└──────────────────────┘
           │
    SQLite (shared volume)
```

**Workflow Pipeline:**

Агент работает по принципу стейт-машины. Основные этапы:

1.  **Task Intake**: Получение задачи на естественном языке.
2.  **Contract Build**: Формирование строгого контракта (входные/выходные переменные, типы, требования).
3.  **Code Generation**: Генерация Lua-кода на основе контракта и найденных примеров (RAG).
4.  **Execution & Lint**: Запуск кода в изолированном Executor. Проверка синтаксиса (luac) и статический анализ (luacheck).
5.  **Test Planning & Generation** (в полном режиме): Создание тест-плана и генерация Lua-тестов.
6.  **Self-Repair**: Если тесты или линтер не прошли, агент анализирует ошибку и пытается исправить код (до 3 итераций).
7.  **User Clarification**: Если задача неясна, агент задаёт уточняющие вопросы и ждёт ответа пользователя.

---

## Режимы запуска

Поддерживается два способа запуска. Выберите один:

| | Launcher | Pure Docker |
|---|---|---|
| Ollama | нативный бинарь на хосте | контейнер |
| GPU-валидация | автоматически (`ollama ps`) | вручную |
| Прогрев модели | автоматически | вручную |
| Требует Ollama на хосте | да | нет |
| Рекомендуется для | демо, GPU-валидация | CI, Windows/Mac без Ollama |

---

## Режим 1 — skebot-launcher

Launcher запускает локальную Ollama, прогревает модель, валидирует GPU-резидентность и поднимает Docker-контейнеры приложения.

### Требования

- Python 3.11+
- [Ollama](https://ollama.com/download) установлена и доступна в `PATH`
- Docker с Compose v2

### Установка лаунчера

```bash
pip install -e ./skebot-launcher
```

### Запуск

```bash
skebot-launcher \
  --model qwen2.5-coder:7b \
  --num-ctx 4096
```

Лаунчер выполняет последовательно:

1. Ищет бинарь `ollama` в `PATH` (или интерактивно спрашивает путь).
2. Стартует `ollama serve` с нужными параметрами (или переиспользует уже работающий сервер).
3. Делает `ollama pull`, если модель не скачана.
4. Отправляет прогревочный запрос.
5. Проверяет через `ollama ps`, что модель загружена как `100% GPU`.
6. Поднимает Docker-контейнеры (`backend-orchestrator`, `executor`, `frontend`).
7. Держит Ollama и контейнеры запущенными до `Ctrl-C`.

### Флаги лаунчера

| Флаг | По умолчанию | Описание |
|---|---|---|
| `--model` | `qwen2.5-coder:7b` | Модель Ollama |
| `--num-ctx` | `4096` | Размер контекстного окна |
| `--num-predict` | `1024` | Максимальная длина генерации |
| `--skip-containers` | — | Запустить только Ollama, без Docker |
| `--skip-gpu-check` | — | Не проверять 100% GPU (CPU-only) |
| `--save-profile` | — | Сохранить конфигурацию как профиль |
| `--profile` | — | Загрузить сохранённый профиль |

---

## Режим 2 — Pure Docker

Все сервисы включая Ollama работают в контейнерах. Ollama на хосте не нужна.

### Требования

- Docker 24+ с Compose v2
- Для GPU: см. раздел [Настройка GPU](#настройка-gpu)

### Запуск

```bash
# 1. Собрать образы
docker compose build

# 2. Поднять стек (профиль containerized включает сервис ollama)
docker compose --profile containerized up -d

# 3. Скачать модель (один раз)
docker compose exec ollama ollama pull qwen2.5-coder:7b

# 4. Открыть http://localhost:3000
```

Проверить, что модель в GPU:

```bash
docker compose exec ollama ollama ps
```

---

## Lua Library & RAG

Skebot использует библиотеку сниппетов для повышения качества кода. Перед генерацией агент ищет подходящие паттерны по тегам и описанию.

### Как добавить свой сниппет

1. Создайте `.lua` файл в `core/src/lua_library/snippets/<категория>/`.
2. В начале файла добавьте метаданные в комментариях:
   ```lua
   -- tags: array, filter, search
   -- desc: Фильтрует массив по заданному предикату
   function filter(t, predicate) ... end
   ```
3. Библиотека загружается динамически при старте или новом запросе.

---

## Уточнения (Clarifications)

Если агент не уверен в деталях задачи, он переходит в состояние `waiting_user_clarification`.

1. В UI появится список вопросов.
2. Через API: `GET /jobs/{id}/clarifications`.
3. Ответ: `POST /jobs/{id}/clarifications/{cid}/answers`.

После получения ответов агент автоматически продолжит работу.

---

## Документация API

Backend Orchestrator предоставляет REST API для управления жизненным циклом генерации кода.

### 1. Генерация кода (Синхронная)

#### `POST /generate`
Основной эндпоинт для прямой генерации кода. Дожидается завершения работы всех агентов (или остановки на уточнение) и возвращает финальный результат.

**Request Body (`TaskEnvelope`):**
```json
{
  "user_prompt": "Из списка email в wf.vars.emails выбери только те, что в домене @example.com",
  "mode": "lowcode_binding",
  "language": "ru",
  "context": {
    "runtime_payload": {
      "wf": {
        "vars": {
          "emails": ["a@test.ru", "b@example.com"]
        }
      }
    }
  },
  "ui_settings": {
    "fast_mode": true,
    "auto_repair": true
  }
}
```

**Response (`CleanGenerateResponse`):**
```json
{
  "code": "{\"result\":\"lua{ ... }lua\"}",
  "suggestions": [
    "Добавьте проверку на пустой список emails",
    "Можно оптимизировать регулярное выражение"
  ]
}
```

---

### 2. Быстрая генерация (Lite Pipeline)

В дополнение к основному пайплайну доступен облегченный эндпоинт `/lua/generate`, который работает быстрее, но без создания тест-плана и формального контракта.

#### `POST /lua/generate`
- **Request**: `{"task": "Текст задачи", "skip_review": false, "max_fixes": 3}`
- **Response**: `{"success": true, "code": "...", "fix_attempts": 0, ...}`
- **Отличие**: Идеально подходит для простых преобразований данных, где не требуется высокая надежность и тестирование edge-cases.

#### `POST /lua/validate`
Проверка синтаксиса и статический анализ Lua-кода.
- **Request**: `{"code": "..."}`
- **Response**: `{"valid": true, "syntax_ok": true, "lint_ok": true, "errors": [], "warnings": []}`

---

### 3. Запуск фоновых задач (Background Jobs)

Для длительных задач с поллингом статуса.

#### `POST /api/chat`
Упрощенный запуск через формат чат-сообщения.
- **Request**: `{"message": "Текст задачи", "fast_mode": true}`
- **Response**: `{"job_id": "uuid", "status": "pending", ...}`

#### `POST /pipeline/run`
Запуск полной задачи с передачей `TaskEnvelope`.
- **Request**: `TaskEnvelope`
- **Response**: `PipelineRunResponse` (содержит `job_id`).

---

### 3. Управление и Мониторинг Job

#### `GET /jobs/{job_id}/history`
Возвращает полную историю событий (Agent Events) и созданных артефактов (Контракт, Тест-план, Код).
- **Поле `status`**: `pending`, `in_progress`, `completed`, `failed`, `waiting_user_clarification`.

#### `POST /jobs/{job_id}/resume`
Возобновляет выполнение задачи, если она была остановлена или находилась в режиме ожидания.

---

### 4. Уточнения (Clarifications)

Если агент зашел в тупик или задача слишком размыта, он создает запрос на уточнение.

#### `GET /jobs/{job_id}/clarifications`
Список активных вопросов от агента.
- **Response**: `[{"clarification_id": "...", "questions": ["..."], "blocking": true}]`

#### `POST /jobs/{job_id}/clarifications/{cid}/answers`
Отправка ответов пользователем.
- **Request**: `{"answers": ["Мой ответ на первый вопрос"]}`
- **Результат**: Задача автоматически переходит в `resume` и продолжает выполнение с учетом новых данных.

---

### 5. Библиотека Lua и Утилиты

#### `GET /lua/library/categories`
Список доступных категорий сниппетов (math, strings, tables и т.д.).

#### `GET /lua/library/category/{category}`
Список всех сниппетов в выбранной категории с их кодом.

#### `POST /add-comments`
Сервисный эндпоинт для автоматического комментирования кода через LLM.
- **Request**: `{"code": "function hello() print(1) end"}`
- **Response**: `{"code": "-- Эта функция выводит 1\nfunction hello() ..."}`

---

### Основные модели данных

#### `TaskEnvelope`
| Поле | Тип | Описание |
|---|---|---|
| `user_prompt` | `string` | Описание задачи на естественном языке |
| `mode` | `enum` | `lowcode_binding` (JSON-обертка) или `plain_lua` |
| `context` | `object` | Данные окружения (переменные `wf.vars`, существующий код) |
| `ui_settings` | `object` | Флаги управления пайплайном (`fast_mode`, `auto_repair` и др.) |

#### `WorkflowStage` (Этапы работы)
1. `task_intake` — Анализ задачи.
2. `contract_build` — Создание формального контракта.
3. `code_generation` — Написание кода.
4. `test_generation` — Создание тестов.
5. `execution` — Запуск и проверка.
6. `repair_analysis` — Анализ ошибок и исправление.
7. `completed` — Успешное завершение.

---

## Тестирование

Для запуска внутренних тестов проекта:

```bash
# Внутри контейнера
docker compose exec backend-orchestrator pytest /app/tests

# На хосте (требуется PYTHONPATH=/app/src)
cd core
export PYTHONPATH=./src
pytest tests/
```

---

## Настройка GPU

### Linux (NVIDIA)

Установить NVIDIA Container Toolkit и перезапустить Docker. Блок `deploy` в `docker-compose.yml` должен быть активен.

### Windows (NVIDIA)

Используйте Docker Desktop с WSL 2 бэкендом. GPU пробрасывается автоматически.

### macOS (Apple Silicon)

Ollama использует Metal. В Docker-контейнере GPU-ускорение для Ollama на Mac пока ограничено, рекомендуется использовать **Режим 1 (Launcher)**.

---

## Смена модели и VRAM

### Протестированные модели

| Модель | VRAM | Качество |
|---|---|---|
| `qwen2.5-coder:3b` | ~3 GB | базовое, быстро |
| `qwen2.5-coder:7b` | ~5 GB | хорошее (рекомендуется) |
| `qwen2.5-coder:14b` | ~9 GB | высокое |
| `starcoder2:15b` | ~9 GB | высокое |

### Смена модели (Pure Docker)

```bash
docker compose exec ollama ollama pull qwen2.5-coder:7b
SKEBOT_OLLAMA_MODEL=qwen2.5-coder:7b docker compose --profile containerized up -d
```

---

## Переменные окружения

Создайте файл `.env` в корне репозитория для настройки Pure Docker режима. Лаунчер передаёт эти параметры автоматически.

| Переменная | По умолчанию | Описание |
|---|---|---|
| `SKEBOT_OLLAMA_MODEL` | `qwen2.5-coder:7b` | Модель для генерации |
| `SKEBOT_OLLAMA_NUM_CTX` | `4096` | Контекстное окно (2048-8192) |
| `SKEBOT_LLM_SERVER_URL` | `http://ollama:11434` | URL инференса |
| `SKEBOT_ARTIFACT_STORE_PATH` | `/app/data/skebot_artifact_store.sqlite3` | База данных job |

---

## Структура проекта

```
task-repo/
├── docker-compose.yml              # Все сервисы; профиль "containerized" включает Ollama
├── skebot-launcher/                # Лаунчер (Python package)
├── frontend/                       # Web UI (FastAPI static / http.server)
├── core/
│   ├── src/                        # Исходный код бэкенда
│   │   ├── backend_orchestrator/   # Pipeline-оркестратор (API 8000)
│   │   ├── skebot_core/            # Агенты (Contract, Coder, Planner)
│   │   ├── executor/               # Изолированный запуск Lua (API 8001)
│   │   ├── lua_library/            # Snippet Library & RAG
│   │   └── lua_validator/          # Линтер и статический анализ
│   └── tests/                      # Unit и интеграционные тесты
└── README.md                       # Данная документация
```

---

## Полезные команды

```bash
# Логи
docker compose logs -f backend-orchestrator

# Список моделей (в контейнере)
docker compose exec ollama ollama list

# Сброс всех данных
docker compose --profile containerized down -v
```
