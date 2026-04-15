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

## API & Управление Job

Pipeline работает асинхронно через Job ID.

- **Статус и история**: `GET /jobs/{id}/history` — возвращает все события, артефакты (контракт, код, результаты тестов).
- **Возобновление**: `POST /jobs/{id}/resume` — если job был остановлен или требует ручного вмешательства.
- **Быстрый режим**: Флаг `fast_mode: true` в запросе пропускает этапы сложного тестирования, ограничиваясь линтером.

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
