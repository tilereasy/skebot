# skebot

 Локальная LLM поднимается через `Ollama`, а `skebot-launcher` стартует `ollama serve`, прогревает выбранную модель и проверяет, что она загружена как `100% GPU`.

## Эталонная конфигурация для демо и проверки

Фиксированная модель:

```bash
ollama pull qwen2.5-coder:3b
```

Фиксированные параметры запуска/проверки:

- `model=qwen2.5-coder:3b`
- `num_ctx=4096`
- `num_predict=256`
- `num_batch=1`
- `parallel=1`

Рекомендуемый запуск `Ollama` вручную:

```bash
OLLAMA_HOST=127.0.0.1:11434 \
OLLAMA_CONTEXT_LENGTH=4096 \
OLLAMA_NUM_PARALLEL=1 \
OLLAMA_MAX_LOADED_MODELS=1 \
OLLAMA_NO_CLOUD=1 \
ollama serve
```

Проверочный запрос к native API `Ollama`:

```bash
curl http://127.0.0.1:11434/api/generate \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "qwen2.5-coder:3b",
    "prompt": "<эталонный запрос организаторов>",
    "stream": false,
    "options": {
      "num_ctx": 4096,
      "num_predict": 256,
      "num_batch": 1
    }
  }'
```

После прогрева модель должна отображаться в `ollama ps` как `100% GPU`. Это целевой режим для проверки без CPU offload на GPU с 8 GB VRAM.

## Запуск через launcher

После установки проекта:

```bash
skebot-launcher \
  --model qwen2.5-coder:3b \
  --num-ctx 4096 \
  --num-predict 256 \
  --num-batch 1 \
  --parallel 1
```

Launcher сам:

- запускает `ollama serve`;
- если нужный порт уже занят работающим `Ollama`, переиспользует этот сервер и не пытается стартовать второй;
- при необходимости делает `ollama pull` выбранной модели;
- отправляет прогревочный запрос;
- валидирует через `ollama ps`, что модель загружена как `100% GPU`;
- затем поднимает docker-compose стек проекта.

Чтобы запустить только `Ollama`, без контейнеров:

```bash
skebot-launcher \
  --model qwen2.5-coder:3b \
  --num-ctx 4096 \
  --num-predict 256 \
  --num-batch 1 \
  --parallel 1 \
  --skip-containers
```

## Примечания

- В контейнеры теперь прокидываются `LLM_SERVER_URL` и дополнительные переменные `OLLAMA_*` с моделью и лимитами запуска.
