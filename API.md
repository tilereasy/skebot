# LocalScript API

Единая актуальная документация по HTTP API проекта.

Сервисы:

- `backend-orchestrator`: `http://localhost:8000`
- `executor`: `http://localhost:8001`

Все запросы и ответы используют JSON.

## Быстрый старт

```bash
export BACKEND_URL=http://localhost:8000
export EXECUTOR_URL=http://localhost:8001
```

Проверка здоровья сервисов:

```bash
curl "$BACKEND_URL/health"
curl "$EXECUTOR_URL/health"
```

Пример ответа:

```json
{
  "status": "ok",
  "service": "backend-orchestrator"
}
```

## Frontend flow

Типичный цикл для UI:

```text
POST /generate
        |
        +--> status=completed
        |      |
        |      +--> показать code и suggestions
        |
        +--> status=waiting_user_clarification
               |
               +--> показать questions
               |
               +--> POST /jobs/{job_id}/clarify
                        |
                        +--> completed
                        +--> waiting_user_clarification
```

Для истории UI:

- `GET /jobs/{job_id}`
- `GET /sessions/{session_id}/jobs`

## Общие сущности

### `TaskEnvelope`

Полный внутренний payload pipeline:

```json
{
  "task_id": "7348208d-a2ea-490d-9c35-f0fef55683e2",
  "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
  "created_at": "2026-04-11T12:00:00Z",
  "language": "ru",
  "mode": "lowcode_binding",
  "user_prompt": "Из полученного списка email получи последний",
  "context": {
    "existing_code": null,
    "runtime_payload": {
      "wf": {
        "vars": {
          "emails": [
            "user1@example.com",
            "user2@example.com",
            "user3@example.com"
          ]
        }
      }
    },
    "files": [],
    "clarification_history": []
  },
  "ui_settings": {
    "show_contract": true,
    "show_test_plan": true,
    "show_stage_summaries": true,
    "auto_execute_tests": true,
    "auto_repair": true,
    "enable_retrieval": true,
    "generate_md_explanation": false
  }
}
```

### Frontend short request

Упрощённый payload для frontend. `existing_code` и `runtime_payload` можно передавать как `null`.

```json
{
  "prompt": "Добавь переменную с квадратом числа",
  "context": {
    "existing_code": null,
    "runtime_payload": null
  }
}
```

Допустимые поля:

| Поле | Тип | Обязательное | Описание |
| --- | --- | --- | --- |
| `prompt` | string | да, если нет `user_prompt` | Текст задачи |
| `user_prompt` | string | да, если нет `prompt` | То же самое, в форме полного envelope |
| `task_id` | UUID | нет | Можно задать снаружи, иначе будет сгенерирован |
| `session_id` | UUID | нет | Можно задать снаружи, иначе будет сгенерирован |
| `created_at` | ISO 8601 | нет | Если не задан, backend подставит текущее UTC время |
| `language` | string | нет | По умолчанию `ru` |
| `mode` | string | нет | По умолчанию `lowcode_binding` |
| `context.existing_code` | string \| null | нет | Исходный binding map для code extension |
| `context.runtime_payload` | object \| null | нет | Runtime-контекст для `wf.vars` / `wf.initVariables` |
| `context.files` | array | нет | Дополнительные файлы |
| `context.clarification_history` | array | нет | История предыдущих уточнений |
| `ui_settings` | object | нет | Если не передано, берутся дефолтные настройки pipeline |

## Frontend endpoints

### POST `/generate`

Запускает полный pipeline и возвращает frontend-friendly результат.

Поддерживает оба формата тела:

- короткий frontend request с `prompt`
- полный `TaskEnvelope`

#### Пример короткого запроса

```bash
curl -X POST "$BACKEND_URL/generate" \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Из полученного списка email получи последний",
    "context": {
      "existing_code": null,
      "runtime_payload": {
        "wf": {
          "vars": {
            "emails": ["user1@example.com", "user2@example.com", "user3@example.com"]
          }
        }
      }
    }
  }'
```

#### Пример ответа

```json
{
  "job_id": "67f4e08e-a10a-4b03-8879-c77ad787cbfd",
  "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
  "status": "completed",
  "current_stage": "completed",
  "iteration_count": 0,
  "stop_reason": "pipeline_completed",
  "code": "{\"lastEmail\":\"lua{return (wf.vars.emails and #wf.vars.emails > 0) and wf.vars.emails[#wf.vars.emails] or nil}lua\"}",
  "questions": [],
  "suggestions": [
    "Если хотите, можно добавить более строгие edge cases и дополнительные проверки формата."
  ]
}
```

#### Ответ при уточнении

```json
{
  "job_id": "2f99e6e4-b147-4170-9d0a-e49b0c597baa",
  "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
  "status": "waiting_user_clarification",
  "current_stage": "user_clarification",
  "iteration_count": 4,
  "stop_reason": "waiting_user_clarification",
  "code": "{\"isoTime\":\"lua{...}lua\"}",
  "questions": [
    "Код сгенерирован, но возникают ошибки времени выполнения. Уточни ожидаемое поведение при сбоях:",
    "Кейс TP-003: expected graceful invalid-input handling"
  ],
  "suggestions": [
    "Код сгенерирован, но возникают ошибки времени выполнения. Уточни ожидаемое поведение при сбоях:",
    "Кейс TP-003: expected graceful invalid-input handling"
  ]
}
```

Поля ответа:

| Поле | Тип | Описание |
| --- | --- | --- |
| `job_id` | UUID | Идентификатор job |
| `session_id` | UUID | Идентификатор сессии |
| `status` | string | Текущий статус job |
| `current_stage` | string | Текущая стадия pipeline |
| `iteration_count` | integer | Число итераций pipeline |
| `stop_reason` | string | Причина текущей остановки |
| `code` | string \| null | Последний доступный code candidate |
| `questions` | string[] | Открытые blocking questions |
| `suggestions` | string[] | User-facing рекомендации и вопросы |

### GET `/jobs/{job_id}`

Возвращает текущий frontend-friendly state job.

Используется:

- для polling
- для восстановления UI после reload
- для получения последнего `code/questions/suggestions`

#### Пример

```bash
curl "$BACKEND_URL/jobs/67f4e08e-a10a-4b03-8879-c77ad787cbfd"
```

#### Ответ

```json
{
  "job_id": "67f4e08e-a10a-4b03-8879-c77ad787cbfd",
  "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
  "status": "completed",
  "current_stage": "completed",
  "iteration_count": 0,
  "stop_reason": "pipeline_completed",
  "code": "{\"lastEmail\":\"lua{...}lua\"}",
  "questions": [],
  "suggestions": [
    "Если хотите, можно добавить более строгие edge cases."
  ],
  "created_at": "2026-04-12T10:00:00Z",
  "updated_at": "2026-04-12T10:00:02Z"
}
```

### POST `/jobs/{job_id}/clarify`

Отправляет ответы на текущие blocking clarification questions и автоматически возобновляет pipeline.

Это frontend-friendly alias поверх:

- `POST /jobs/{job_id}/clarifications/{clarification_id}/answers`
- `POST /jobs/{job_id}/resume`

#### Request

```json
{
  "answers": [
    "При отсутствии DATUM или TIME вернуть null",
    "Формат должен быть ISO 8601"
  ]
}
```

#### Response

Тот же shape, что и у `POST /generate`.

Если job завершился:

- `status=completed`

Если после ответа нужны новые уточнения:

- `status=waiting_user_clarification`

### GET `/sessions/{session_id}/jobs`

Возвращает список job в сессии в frontend-friendly формате.

#### Пример

```bash
curl "$BACKEND_URL/sessions/c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d/jobs"
```

#### Ответ

```json
[
  {
    "job_id": "67f4e08e-a10a-4b03-8879-c77ad787cbfd",
    "session_id": "c7f75f84-b930-4f6b-b9fc-ebd13f2d0c8d",
    "status": "completed",
    "current_stage": "completed",
    "iteration_count": 0,
    "stop_reason": "pipeline_completed",
    "created_at": "2026-04-12T10:00:00Z",
    "updated_at": "2026-04-12T10:00:02Z",
    "code": "{\"lastEmail\":\"lua{...}lua\"}",
    "questions": [],
    "suggestions": [
      "Если хотите, можно добавить более строгие edge cases."
    ]
  }
]
```

## Internal orchestrator endpoints

### POST `/pipeline/run`

Канонический внутренний endpoint для запуска полного pipeline по полному `TaskEnvelope`.

#### Request

Только `TaskEnvelope`.

#### Response

```json
{
  "job_id": "04ba437d-043f-4268-bd8e-df38841183d7",
  "status": "completed",
  "current_stage": "completed",
  "iteration_count": 0,
  "stop_reason": "pipeline_completed"
}
```

### POST `/jobs/run`

Legacy alias для `POST /pipeline/run`.

### POST `/jobs/{job_id}/resume`

Возобновляет уже существующий job без новых ответов пользователя.

Используется, если внешний клиент сам изменил контекст и хочет просто перезапустить pipeline.

### GET `/jobs/{job_id}/history`

Возвращает полную историю артефактов и событий job.

Используется для:

- debugging
- анализа причин падений
- аудита contract/test/code iterations

### GET `/jobs/{job_id}/clarifications`

Возвращает raw clarification threads для job.

### POST `/jobs/{job_id}/clarifications/{clarification_id}/answers`

Отправляет ответы на конкретный clarification thread, но не делает auto-resume.

После этого клиент сам вызывает `POST /jobs/{job_id}/resume`.

## Typical stop reasons

Наиболее частые значения `stop_reason`:

- `pipeline_completed`
- `waiting_user_clarification`
- `code_repair_limit_exhausted`
- `test_regeneration_limit_exhausted`
- `contract_regeneration_limit_exhausted`
- `total_iteration_limit_exhausted`
- `executor_root_cause`
- `executor_runtime_mismatch`
- `auto_execute_tests_disabled`
- `auto_repair_disabled`

## Health endpoints

### GET `/health`

Есть у обоих сервисов:

- `backend-orchestrator`
- `executor`

Пример:

```json
{
  "status": "ok",
  "service": "backend-orchestrator"
}
```
