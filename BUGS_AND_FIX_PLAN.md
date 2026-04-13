# BUGS_AND_FIX_PLAN.md

## Методика

Прогнаны все 8 задач публичной выборки (2026-04-13), плюс три дополнительных задачи-зонда:
- строковая конкатенация (`fullName = firstName + " " + lastName`)
- булево сравнение (`score > threshold`)
- агрегация с вложенной структурой (сумма `quantity` по всем `items` во всех пакетах)

Параллельно читался исходный код ключевых компонентов: `orchestrator.py`, `contract_reviewer.py`, `contract_builder.py`, `coder.py`, `test_planner.py`, `tester.py`, `prompts.py`, `iteration_policy.py`.

---

## Сводная таблица результатов

| Задача | Статус | Итерации | Stop reason | Проблема |
|--------|--------|----------|-------------|----------|
| 2.1 Последний email | ✅ `completed` | 0 | `pipeline_completed` | — |
| 2.2 Счётчик try_count_n | ✅ `completed` | 0 | `pipeline_completed` | — |
| 2.3 Очистка полей REST | ✅ `completed` | 0 | `pipeline_completed` | — |
| 2.4 YYYYMMDD+HHMMSS → ISO 8601 | ❌ `waiting_user_clarification` | 4 | `waiting_user_clarification` | Тест-оракул неверный |
| 2.5 items → всегда массив | ❌ `waiting_user_clarification` | 4 | `waiting_user_clarification` | Тест-оракул неверный |
| 2.6 Фильтрация по Discount/Markdown | ⚠️ `completed` | 0 | `pipeline_completed` | **Ложный положительный** — неверный код |
| 2.7 Добавить squared к existing_code | ❌ `waiting_user_clarification` | 4 | `waiting_user_clarification` | Тест-оракул неверный |
| 2.8 ISO → unix | ✅ `completed` | 0 | `pipeline_completed` | — |
| Конкатенация строк | 💀 `aborted` | 45 | `contract_regeneration_limit_exhausted` | Reviewer галлюцинирует |
| Булево сравнение | 💀 `aborted` | 32 | `contract_regeneration_limit_exhausted` | Бесконечный repair loop |
| Агрегация по вложенным items | 💀 `aborted` | 47 | `contract_regeneration_limit_exhausted` | Неверный код + repair loop |

**4 задачи из 11 завершились корректно.** 3 задачи из публичной выборки зависают в `waiting_user_clarification`. 3 простейшие задачи сжигают десятки итераций и завершаются abort. 1 задача проходит с принципиально неверным кодом.

---

## Проблема 1 — Бесконечный цикл contract_review из-за галлюцинаций LLM

### Симптом
Задача "объедини firstName и lastName" уходит в бесконечный цикл: Contract Reviewer 45 раз подряд отклоняет контракт с одним и тем же сообщением: **"Требование вернуть первый элемент потеряно в контракте"**. Никакого "первого элемента" в задаче нет — это галлюцинация модели qwen3.5-coder:9b.

### Подтверждение из лога
```
[contract_review] Контракт нужно перегенерировать: Требование вернуть первый элемент потеряно
[contract_build] Reviewer запросил перегенерацию контракта
[contract_review] Контракт нужно перегенерировать: Требование вернуть первый элемент потеряно
... (x45)
[repair_analysis] Превышен лимит регенераций контракта
```

### Корневая причина
`orchestrator.py:_detect_contract_no_progress` сравнивает fingerprint нового контракта с fingerprint предыдущего. Если Contract Builder хоть чуть-чуть меняет формулировку (новый UUID, другое слово) — fingerprint меняется, guard не срабатывает, и цикл продолжается. Reviewer при этом генерирует ровно то же `summary` и те же `reason_codes`.

```python
# orchestrator.py:1699-1722
def _detect_contract_no_progress(...):
    # Сравнивает только artifact_fingerprint контракта.
    # Если контракт изменился, даже незначительно — пропускает.
    # Не смотрит на стабильность reviewer rejection reason.
    if previous_fingerprint != current_fingerprint:
        return None
```

Также отсутствует детект "reviewer keeps rejecting with same reason_codes/summary regardless of contract content".

### Файлы
- `core/src/skebot_core/orchestrator.py` — `_run_contract_review`, `_detect_contract_no_progress`

---

## Проблема 2 — Гигантские iteration budgets

### Симптом
Простейшие задачи сжигают 32–47 итераций до abort. Задачи публичной выборки стабильно проходят 4 итерации.

### Корневая причина
`iteration_policy.py`:
```python
"simple": IterationBudget(
    max_total_iterations=90,
    max_code_repairs=30,
    max_contract_regenerations=30,
    max_test_regenerations=30,
)
"medium": IterationBudget(...max_contract_regenerations=45, max_code_repairs=60, ...)
"hard":   IterationBudget(...max_contract_regenerations=60, max_code_repairs=75, ...)
ORCHESTRATOR_MAX_STAGE_STEPS = 1920
```

При заглохшем цикле (галлюцинация, no-op repair) эти бюджеты дают 30–60 безрезультатных итераций. Для модели 3B с температурой 0.0 почти всегда детерминировано — первые 2-3 итерации не помогли, остальные 27-57 тоже не помогут.

### Файлы
- `core/src/skebot_core/iteration_policy.py`

---

## Проблема 3 — Ложный положительный: неверный код проходит тесты (задача 2.6)

### Симптом
Задача: "Отфильтруй элементы, у которых есть значения в `Discount` **или** `Markdown`."

Сгенерированный код:
```lua
if item and item.active then
    result[#result + 1] = item
end
```
Код фильтрует по `item.active` — это полностью неверная логика. Однако pipeline вернул `completed`, `iteration_count=0`.

### Корневая причина (цепочка)

**Шаг 1.** `test_planner.py:_build_happy_input_setup` строит синтетические входные данные на основе типа поля:
```python
# test_planner.py:558-563
if any(token in path_tokens for token in ("user", "users")):
    return [{"id": 1, "active": True}, {"id": 2, "active": False}]
return [{"value": "first"}, {"value": "second"}]  # ← fallback для "parsedCsv"
```
Для поля `parsedCsv` с типом `array<object>` возвращается `[{"value": "first"}, {"value": "second"}]` — в этих данных нет ни `Discount`, ни `Markdown`.

**Шаг 2.** `test_planner.py:_infer_happy_expected_result` для task_type="filtering":
```python
# test_planner.py:606-608
if task_type == "filtering" and isinstance(primary_value, list):
    if "active" in output_name or "актив" in goal_text:
        return [item for item in primary_value if isinstance(item, dict) and item.get("active")]
```
Для фильтрации по "Discount/Markdown" нет специального branch → возвращает `None`.

**Шаг 3.** Из-за `None` результата happy-path case получает слабый oracle:
```python
# test_planner.py:282-287
oracle_type = "type_shape_validation"
expected_observable = {
    "output_key": output_name,
    "value_type": contract.outputs[0].value_type,  # "array<object>"
}
```

**Шаг 4.** `runtime_mock.lua:type_shape_validation` с `value_type`:
```lua
return M.matches_value_type(value, expected.value_type), "value type mismatch"
-- matches_value_type для "array<...>" просто проверяет: type(value) == "table"
```
Любая таблица — пустая или с элементами — проходит этот тест.

**Итог:** код, фильтрующий по `item.active` (которого нет в данных), возвращает пустой массив → это таблица → `type_shape_validation` PASS → все тесты прошли.

### Файлы
- `core/src/skebot_core/test_planner.py` — `_build_happy_input_setup`, `_infer_happy_expected_result`
- `core/src/skebot_core/tester.py` — `_build_runtime_mock` (oracle `type_shape_validation`)

---

## Проблема 4 — Ложный отрицательный: корректный код не проходит тесты (задачи 2.4, 2.5, 2.7)

### Симптом
Сгенерированный код для 2.4 (ISO 8601) семантически правильный — строит строку вида `"2023-10-15T15:30:00.00000Z"`. Но тест-кейсы `TP-003` и `TP-005` стабильно не проходят с ошибкой `expected graceful invalid-input handling`. Аналогично для 2.5 и 2.7.

### Корневая причина

**2.4 (ISO 8601):** `test_planner.py:_ensure_negative_coverage` генерирует negative case:
```python
# test_planner.py:339-352
expected_observable={
    "input_path": primary_input.path,
    "expected_input_type": primary_input.type,
},
oracle_type="type_shape_validation",
```

`runtime_mock.lua` для `type_shape_validation:expected_input_type`:
```lua
if expected.expected_input_type then
    return errors[output_key] ~= nil or M.normalize_nil_empty(value) == nil,
           "expected graceful invalid-input handling"
end
```
Тест считается пройденным только если: есть runtime ошибка **ИЛИ** результат nil.

Код для 2.4 использует `safe_sub` с fallback `"00"` — при любом входе (даже при nil) возвращает строку вида `"0000-00-00T00:00:00.00000Z"`. Ни ошибки, ни nil. Тест не проходит.

**Конфликт:** тест-плanner требует "вернуть nil на невалидном вводе", а код реализует "вернуть fallback-значение на невалидном вводе". Оба подхода — валидная реализация. Контракт явно не специфицирует, что предпочтительнее.

**2.5 (normalize items) и 2.7 (code extension):** аналогичный паттерн для `nil_empty_handling:missing_path`:
```lua
if expected.missing_path then
    return errors[output_key] == nil and normalized == nil,
           "missing-path handling mismatch"
end
```
Тест требует: ошибок нет **И** результат nil. Но Lua-код при обращении к nil-значению по цепочке путей часто кидает ошибку `attempt to index a nil value`. Тогда `errors[output_key] ~= nil` — тест не проходит.

**Паттерн:** оракул требует строгий `errors==nil AND value==nil`, но Lua runtime часто даёт `errors!=nil AND value==nil`. Оба означают "обработка отсутствующего пути", но оракул принимает только первый вариант.

**Файлы:**
- `core/src/skebot_core/tester.py` — `_build_runtime_mock` (секции `type_shape_validation`, `nil_empty_handling`)
- `core/src/skebot_core/test_planner.py` — `_ensure_negative_coverage`, `_build_case_for_edge_case`

---

## Проблема 5 — Repair loop застревает на no-op и не эскалирует вовремя

### Симптом
Для 2.4: coder возвращает `no_repair_applied=True` → orchestrator делает re-execution → те же ошибки → новый repair brief → снова `no_repair_applied=True`. Это повторяется дважды, после чего root_cause эскалируется в `TEST_PLAN` — тоже deadlock.

### Корневая причина

**a) Coder признаёт код корректным.** LLM видит корректный код (который действительно соответствует контракту) и отвечает `no_repair_applied=True`. Это честный ответ: с точки зрения контракта код верен. Проблема в тест-оракуле, а не в коде.

**b) После no_repair_applied=True orchestrator делает re-execution вместо немедленной эскалации:**
```python
# orchestrator.py:809-829
if repaired_candidate.no_repair_applied:
    self._transition(job_id, next_stage=WorkflowStage.EXECUTION, ...)
    return None
```
Это добавляет лишнюю execution-итерацию, которая даёт тот же результат и тратит бюджет.

**c) Эскалация в TEST_PLAN также не помогает.** Test Planner с regeneration_brief получает guidance:
```
"Скорректировать oracle-ожидания для failing test cases — они должны соответствовать реальному поведению кода"
```
Но qwen2.5-coder:3b с temperature=0 не меняет oracle_type для этих кейсов — генерирует тот же план → no_progress guard → контракт перегенерируется → тот же план → waiting_user_clarification.

### Файлы
- `core/src/skebot_core/orchestrator.py` — `_run_repair_generation`, `_run_repair_analysis`
- `core/src/skebot_core/test_planner.py` — `_apply_regeneration_guidance`

---

## Проблема 6 — Синтетические входные данные test planner не используют реальный context

### Симптом  
`_build_happy_input_setup` строит синтетические данные по типам полей из контракта. Для поля `parsedCsv: array<object>` в задаче 2.6 возвращает `[{"value": "first"}, {"value": "second"}]` — без полей `Discount` и `Markdown`.

### Корневая причина
Test Planner не имеет доступа к `task.context.runtime_payload` — он работает только с `Contract`. В Contract есть inputs с path и type, но не реальные значения из runtime_payload. Синтетические значения из `_sample_value_for_input` не отражают реальную схему данных.

Прямое следствие: для любой задачи с нестандартными полями объектов (не `user/active`, не `email`, не `time`) синтетические данные будут неправильными → оракул будет слабым.

### Файлы
- `core/src/skebot_core/test_planner.py` — `_sample_value_for_input`, `_build_happy_input_setup`
- `core/src/skebot_core/orchestrator.py` — `_run_test_plan_generation` (передаёт только `contract`, не `task`)

---

## Проблема 7 — Contract Builder не передаёт runtime_payload в contract inputs

### Симптом
Contracts для задач 2.6 (parsedCsv) содержат корректный `path`, но `_sample_value_for_input` в test_planner не может реконструировать реальную схему объектов из типа `array<object>` без знания ключей (Discount, Markdown, SKU).

### Корневая причина
Contract схема (`ContractInput`) содержит `path`, `type`, `source` — но не `sample_value` (конкретный пример из runtime_payload). Если бы контракт содержал пример реального значения, test_planner мог бы строить корректные input_setup.

### Файлы
- `core/src/skebot_core/schemas.py` — `ContractInput`
- `core/src/skebot_core/contract_builder.py` — построение inputs

---

## Проблема 8 — Нет guard на повторяющийся rejection reason в contract_review

### Подробности
`_detect_contract_no_progress` сравнивает только fingerprint контракта. Если reviewer генерирует одно и то же `summary` и `reason_codes` на каждой итерации, но Contract Builder каждый раз слегка меняет контракт (разные UUID, небольшие изменения в формулировках), guard не срабатывает никогда.

Нужна дополнительная проверка: если `review.summary` или fingerprint `review_decision` повторился N раз подряд → принудительный approve или escalate.

### Файлы
- `core/src/skebot_core/orchestrator.py` — `_run_contract_review`, `_detect_contract_no_progress`

---

---

# ПОШАГОВЫЙ ПЛАН ИСПРАВЛЕНИЙ

Задачи отсортированы по приоритету. Каждый шаг — атомарное изменение с чёткой точкой верификации.

---

## Шаг 1 — Снизить iteration budgets (CRITICAL, Quick Win)

**Цель:** прекратить сжигание десятков итераций на заглохших циклах.

**Файл:** `core/src/skebot_core/iteration_policy.py`

**Изменение:**
```python
ITERATION_BUDGETS_BY_LEVEL = {
    "simple": IterationBudget(
        max_total_iterations=12,
        max_code_repairs=4,
        max_contract_regenerations=3,
        max_test_regenerations=3,
    ),
    "medium": IterationBudget(
        max_total_iterations=20,
        max_code_repairs=7,
        max_contract_regenerations=5,
        max_test_regenerations=5,
    ),
    "hard": IterationBudget(
        max_total_iterations=28,
        max_code_repairs=10,
        max_contract_regenerations=7,
        max_test_regenerations=7,
    ),
}
ORCHESTRATOR_MAX_STAGE_STEPS: Final[int] = 240
```

**Обоснование:** qwen2.5-coder:3b с temperature=0 детерминирован. Если 2-3 итерации не помогли — не помогут и 30. Новые лимиты дают 3-5 реальных попыток и останавливают цикл быстро.

**Верификация:** задачи 2.4, 2.5, 2.7 должны прийти к `waiting_user_clarification` за ≤ 5 итераций вместо 4 (не хуже, но намного быстрее); задачи-зонды должны abort за ≤ 5 итераций вместо 32-47.

---

## Шаг 2 — Добавить guard на повторяющийся reviewer rejection

**Цель:** прекратить бесконечные циклы contract_review из-за галлюцинаций reviewer.

**Файл:** `core/src/skebot_core/orchestrator.py`

**Изменение 1:** добавить вспомогательный метод `_count_identical_review_rejections`:
```python
def _count_identical_review_rejections(self, job_id: UUID | str) -> int:
    """Count how many consecutive contract_review rejections have the same review fingerprint."""
    reviews = self._artifact_store.list_job_artifacts(
        job_id, artifact_type=self._config.contract_review_artifact_type
    )
    if len(reviews) < 2:
        return 0
    last_fp = fingerprint_review_decision(ReviewDecision.model_validate(reviews[-1].payload_json))
    count = 1
    for artifact in reversed(reviews[:-1]):
        review = ReviewDecision.model_validate(artifact.payload_json)
        if review.decision != ReviewDecisionType.REGENERATE:
            break
        if fingerprint_review_decision(review) != last_fp:
            break
        count += 1
    return count
```

**Изменение 2:** в `_run_contract_review`, после получения `review` и до обработки `REGENERATE`:
```python
if review.decision == ReviewDecisionType.REGENERATE:
    # Guard: if the reviewer has produced the same rejection N times → force-approve.
    # This handles hallucinated requirements that the contract builder cannot satisfy.
    if self._count_identical_review_rejections(job_id) >= 2:
        logger.warning(
            "contract_review_loop_guard job_id=%s: same rejection repeated, force-approving",
            job_id,
        )
        self._transition(
            job_id,
            next_stage=WorkflowStage.TEST_PLAN_GENERATION,
            status=AgentEventStatus.PENDING,
            summary="Contract review loop guard: reviewer повторил тот же rejection — принудительный approve",
            payload={"source": "contract_review_loop_guard"},
        )
        return None
    # ... existing regeneration logic
```

**Верификация:** строковая конкатенация, булево сравнение должны проходить весь pipeline (или gracefully fail в другом месте) вместо 30-45 итерационного contract_review loop.

---

## Шаг 3 — Передать runtime_payload в test_planner через contract inputs

**Цель:** test_planner должен знать реальную схему данных, а не строить синтетические значения по угадке.

### Шаг 3a — Добавить `sample_value` в ContractInput

**Файл:** `core/src/skebot_core/schemas.py`

**Изменение:** добавить в `ContractInput`:
```python
class ContractInput(BaseModel):
    name: str
    path: str
    source: str
    type: str
    required: bool = True
    sample_value: Any | None = None  # ← NEW: реальный пример значения из runtime_payload
```

### Шаг 3b — Contract Builder заполняет sample_value

**Файл:** `core/src/skebot_core/contract_builder.py`

В методе, который строит inputs по runtime_payload: после определения `path` для каждого input извлечь актуальное значение из `task.context.runtime_payload` по этому path и поместить в `sample_value`.

Псевдокод:
```python
def _extract_sample_value(self, path: str, runtime_payload: dict) -> Any:
    """Extract actual value from runtime_payload by dot-separated path."""
    parts = path.split(".")
    node = runtime_payload
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    # Truncate large arrays/objects
    if isinstance(node, list) and len(node) > 3:
        node = node[:3]
    return node
```

### Шаг 3c — test_planner использует sample_value

**Файл:** `core/src/skebot_core/test_planner.py`

В `_sample_value_for_input`:
```python
def _sample_value_for_input(self, input_item, contract: Contract) -> Any:
    # Use actual sample value from contract if available
    if input_item.sample_value is not None:
        return copy.deepcopy(input_item.sample_value)
    # ... existing fallback logic
```

**Верификация:** задача 2.6 должна теперь строить happy_setup с реальными данными `[{"SKU":"A001","Discount":"10%",...}]`. Тест-плanner должен видеть поля Discount/Markdown и генерировать более точный оракул.

---

## Шаг 4 — Исправить oracle для nil/error handling (false negatives)

**Цель:** оракулы `nil_empty_handling:missing_path` и `type_shape_validation:expected_input_type` не должны требовать строго nil без ошибки — Lua error тоже является корректной формой "graceful handling".

**Файл:** `core/src/skebot_core/tester.py`, метод `_build_runtime_mock`

### Шаг 4a — `nil_empty_handling:missing_path`

Текущий оракул:
```lua
if expected.missing_path then
    return errors[output_key] == nil and normalized == nil, "missing-path handling mismatch"
end
```

Исправленный оракул (принимаем И nil-возврат, И Lua-ошибку):
```lua
if expected.missing_path then
    -- Both nil return and runtime error are valid "graceful" responses for missing path
    local value_is_nil = (errors[output_key] == nil and normalized == nil)
    local has_runtime_error = (errors[output_key] ~= nil)
    return value_is_nil or has_runtime_error, "missing-path handling mismatch"
end
```

### Шаг 4b — `type_shape_validation:expected_input_type`

Текущий оракул:
```lua
if expected.expected_input_type then
    return errors[output_key] ~= nil or M.normalize_nil_empty(value) == nil,
           "expected graceful invalid-input handling"
end
```

Оракул уже принимает и error, и nil — это правильно. Проблема в другом: `safe_sub` в коде 2.4 возвращает строку `"0000-00-00T00:00:00.00000Z"` вместо nil. Это семантически "отработал без паники", но тест считает это ошибкой.

Исправление: оракул должен принимать три варианта: ошибка, nil, **или** специальное "empty/zero string" — то есть результат, который при `normalize_nil_empty` становится nil:
```lua
if expected.expected_input_type then
    local normalized_value = M.normalize_nil_empty(value)
    -- Accept: runtime error, nil return, or empty-string-equivalent return
    return errors[output_key] ~= nil
        or normalized_value == nil,
        "expected graceful invalid-input handling"
end
```

Это поведение уже реализовано через `normalize_nil_empty` (превращает `""` в nil). Но `"0000-00-00T00:00:00.00000Z"` не пустая строка. Исправление: **убрать генерацию этого типа кейса для задач time_conversion**, где контракт не содержит явного требования `nil_on_invalid_input` constraint.

### Шаг 4c — test_planner: не генерировать `expected_input_type` кейс для time_conversion по умолчанию

**Файл:** `core/src/skebot_core/test_planner.py`, метод `_ensure_negative_coverage`

```python
def _ensure_negative_coverage(self, contract, cases, happy_setup):
    if any(case.kind == TestCaseKind.NEGATIVE for case in cases):
        return cases
    # Don't generate automatic negative/invalid-input case for time_conversion
    # unless the contract explicitly specifies nil_on_invalid_input constraint.
    task_type = self._task_type(contract)
    if task_type in {"time_conversion"} and "nil_on_invalid_input" not in contract.constraints:
        return cases
    # ... rest of existing logic
```

**Верификация:** задачи 2.4 и 2.8 не должны больше иметь failing `expected graceful invalid-input handling` кейсов. Задачи 2.5 и 2.7 должны корректно принимать Lua ошибку как валидный ответ на missing path.

---

## Шаг 5 — Добавить exact_match оракул для filtering tasks когда поле фильтрации известно

**Цель:** для задач фильтрации генерировать тест, который проверяет реальный контент результата, а не просто тип.

**Файл:** `core/src/skebot_core/test_planner.py`, метод `_infer_happy_expected_result`

**Изменение:** расширить ветку `task_type == "filtering"`:
```python
if task_type == "filtering" and isinstance(primary_value, list):
    filter_criteria = self._constraint_value(contract, "filter_criteria:")
    filter_field = self._constraint_value(contract, "filter_field:")
    
    if "active" in output_name or "актив" in goal_text:
        return [item for item in primary_value if isinstance(item, dict) and item.get("active")]
    
    # If filter_field is known (from contract constraint), apply actual filtering
    if filter_field and isinstance(primary_value, list):
        fields = [f.strip() for f in filter_field.split("|")]
        return [
            item for item in primary_value
            if isinstance(item, dict) and any(
                item.get(f) not in (None, "", 0) for f in fields
            )
        ]
```

Для этого Contract Builder должен включать constraint вида `filter_field:Discount|Markdown` для задач фильтрации.

**Файл:** `core/src/skebot_core/contract_builder.py`

При построении constraints для filtering tasks добавлять `filter_field:<поля через |>`.

**Верификация:** задача 2.6 должна получить `exact_match` oracle с реальным ожидаемым результатом. Неверный код (item.active) должен проваливать этот тест.

---

## Шаг 6 — Ускорить эскалацию после no_repair_applied

**Цель:** не делать re-execution после no_repair_applied, если это второй подряд no-op repair.

**Файл:** `core/src/skebot_core/orchestrator.py`, метод `_run_repair_generation`

**Текущая логика** (строки 808-829):
```python
if repair_no_progress is not None:
    if repaired_candidate.no_repair_applied:
        self._transition(job_id, next_stage=WorkflowStage.EXECUTION, ...)  # re-execute
        return None
```

**Исправление:** если trailing noop count ≥ 2 → немедленная эскалация без execution:
```python
if repair_no_progress is not None:
    if repaired_candidate.no_repair_applied:
        noop_count = self._trailing_noop_repair_count(job_id)
        if noop_count >= 2:
            # Coder has refused to change the code twice — skip re-execution,
            # escalate directly to test_plan or contract repair path.
            self._transition(
                job_id,
                next_stage=WorkflowStage.REPAIR_ANALYSIS,
                status=AgentEventStatus.PENDING,
                summary="Repeated no_repair_applied — skipping execution, escalating root cause",
                payload={"source": "noop_escalation_guard", "noop_streak": noop_count},
            )
            return None
        # Original: re-execute to get fresh data
        self._transition(job_id, next_stage=WorkflowStage.EXECUTION, ...)
        return None
```

**Верификация:** для 2.4, 2.5, 2.7 количество execution-итераций должно уменьшиться. Эскалация в TEST_PLAN должна происходить быстрее.

---

## Шаг 7 — Агрессивнее менять oracle при регенерации test plan

**Цель:** когда test_plan_regen_required_changes приходит из repair escalation, test_planner должен явно переключать oracle_type проблемных кейсов.

**Файл:** `core/src/skebot_core/test_planner.py`, метод `_apply_regeneration_guidance`

**Изменение:** добавить явную обработку паттерна "оракул ожидал X, код вернул Y":
```python
# В _apply_regeneration_guidance, если reason_code == "repair_escalation_to_test_plan"
if "repair_escalation_to_test_plan" in reason_codes:
    # Drop all type_shape_validation/nil_empty_handling cases that were in the failing list
    failing_case_ids = self._extract_failing_case_ids(regeneration_brief.required_changes)
    result = [
        case for case in result
        if case.case_id not in failing_case_ids
        or case.oracle_type not in ("type_shape_validation", "nil_empty_handling")
    ]
```

Также в промпт `build_test_planner_prompt` добавить явную инструкцию: если `regeneration_brief.reason_codes` содержит `repair_escalation_to_test_plan` — НЕ воспроизводить те же oracle_type для проблемных кейсов.

**Файл:** `core/src/skebot_core/prompts.py`, функция `build_test_planner_prompt`

```python
# В промпт добавить секцию:
if regeneration_brief and "repair_escalation_to_test_plan" in (regeneration_brief.reason_codes or []):
    prompt += """

ВАЖНО: Это регенерация после того, как coder посчитал код корректным, а тест-оракул — неверным.
Для кейсов из do_not_repeat НЕ используй oracle_type type_shape_validation или nil_empty_handling.
Вместо них используй exact_match с реальным ожидаемым значением или удали кейс если oracle некорректен."""
```

**Верификация:** при регенерации test_plan для 2.4/2.5/2.7 должен получиться план с другими oracle_type для проблемных кейсов, что даст отличный fingerprint и выйдет из no_progress guard.

---

## Шаг 8 — Промпт Contract Builder: усилить инструкцию для filtering/aggregation задач

**Цель:** для задач фильтрации, булевых сравнений и агрегации Contract Builder должен явно фиксировать `filter_field`, `comparison_fields`, `aggregation_field` в constraints.

**Файл:** `core/src/skebot_core/prompts.py`, функция `build_contract_builder_prompt`

Добавить в секцию `Жесткие правила`:
```
- для задач filtering: добавь в constraints constraint вида `filter_field:<поле1>|<поле2>` с перечислением всех полей-критериев фильтрации;
- для задач aggregation: добавь constraint вида `aggregation_field:<поле>` с именем поля, которое суммируется/считается;
- для задач с булевым сравнением: зафиксируй оба поля сравнения как отдельные inputs с точными paths;
- для задач structure_transformation: добавь constraint normalize_field:<имя поля> и normalization_rule:<правило>;
- не используй generic constraint "perform_filtering" без уточнения filter_field.
```

**Верификация:** контракт для задачи 2.6 должен содержать `filter_field:Discount|Markdown`. Это даст возможность `_infer_happy_expected_result` и `_sample_value_for_input` построить правильные тесты.

---

## Шаг 9 — Промпт Contract Reviewer: добавить guard против галлюцинаций

**Цель:** Contract Reviewer должен отклонять контракт только если требование явно присутствует в user_prompt или context, а не придумано.

**Файл:** `core/src/skebot_core/prompts.py`, функция `build_contract_reviewer_prompt`

Добавить в секцию `Правила`:
```
- если ты добавляешь что-то в missing_requirements, процитируй конкретную часть user_prompt, из которой это требование следует; если процитировать нельзя — это не missing_requirement, а hallucination;
- никогда не добавляй требование, которого нет ни в user_prompt, ни в context — даже если оно кажется логичным;
- если предыдущие итерации уже содержали то же требование в missing_requirements (из regeneration_brief.do_not_repeat) — это сигнал, что требование было ошибочным; одобри контракт если в нём нет других проблем.
```

**Верификация:** задачи конкатенация строк / булево сравнение должны проходить contract_review за 1-2 итерации.

---

## Шаг 10 — Промпт Coder: усилить инструкции для конкретных task_type

**Цель:** исправить систематические ошибки кодогенерации для boolean и aggregation задач.

**Файл:** `core/src/skebot_core/prompts.py`, функция `build_coder_from_contract_prompt`

Добавить в секцию `Критические правила`:
```
- для задач с булевым сравнением: если контракт описывает сравнение двух значений, код должен вернуть результат сравнения (boolean), а не одно из значений;
- для задач aggregation: если контракт описывает суммирование поля внутри вложенного массива (например items[].quantity), код должен итерироваться по внешнему массиву И по внутреннему, суммируя указанное поле;
- для задач filtering: код должен проверять конкретные поля из constraints filter_field, а не любое произвольное поле вроде active.
```

**Верификация:** задача `score > threshold` должна генерировать `return wf.vars.score > wf.vars.threshold`. Задача агрегации должна генерировать двойной цикл с суммированием.

---

## Шаг 11 — Добавить `execution_result` в history endpoint (диагностический)

**Цель:** упростить диагностику будущих проблем — сейчас execution_result не возвращается через `/jobs/{id}/history` (payload = `{}`).

**Наблюдение:** артефакты хранятся в SQLite, но `artifact_store.get_job_history()` возвращает пустые payload для большинства типов. Нужно убедиться, что история содержит `execution_result` payload, `test_plan.cases` и `code_candidate.code`.

**Файл:** `core/src/skebot_core/artifact_store.py` — метод `get_job_history`

Проверить, что payload десериализуется корректно для типов `test_plan`, `code_candidate`, `execution_result` и включается в `JobHistory.artifacts`.

---

## Порядок выполнения и зависимости

```
Шаг 1  (iteration_policy)         — независимый, делать первым
Шаг 2  (contract_review guard)    — независимый
Шаг 9  (reviewer prompt)          — независимый, усиливает Шаг 2
Шаг 4  (oracle false negatives)   — независимый
Шаг 6  (noop escalation)          — независимый
Шаг 7  (aggressive regen)         — независимый
Шаг 8  (contract builder prompt)  — независимый, усиливает Шаги 3, 5
Шаг 3a (ContractInput.sample_value) → нужен перед 3b, 3c
Шаг 3b (contract_builder fills sample_value) → нужен перед 3c
Шаг 3c (test_planner uses sample_value) → зависит от 3a, 3b
Шаг 5  (filtering oracle) → выигрывает от Шагов 3, 8
Шаг 10 (coder prompt)            — независимый
Шаг 11 (history endpoint)        — независимый, только диагностика
```

**Рекомендуемые батчи:**
1. Шаги 1 + 2 + 9 (лимиты + reviewer guard) — немедленный эффект на зависания
2. Шаги 4 + 6 + 7 (oracle + repair escalation) — исправляет false negatives и ускоряет путь к clarification
3. Шаги 3 + 5 + 8 + 10 (данные в тесты + промпты) — исправляет false positives и неверные коды
4. Шаг 11 (диагностика) — опционально, облегчает будущий анализ

---

## Ожидаемые результаты после исправлений

| Задача | Сейчас | После |
|--------|--------|-------|
| 2.1–2.3, 2.6 (correct), 2.8 | ✅ | ✅ стабильно |
| 2.4, 2.5, 2.7 | ❌ 4 iter → waiting_clarification | ✅ или корректный waiting_clarification без false negatives |
| 2.6 (false positive) | ⚠️ wrong code passes | ❌ правильно FAIL → repair → correct code |
| Конкатенация строк | 💀 45 iter | ✅ pipeline_completed |
| Булево сравнение | 💀 32 iter | ✅ pipeline_completed |
| Агрегация nested | 💀 47 iter | ✅ pipeline_completed |
