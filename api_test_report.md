# API Test Report — LowCode Lua Pipeline

**Date:** 2026-04-13  
**Backend:** `http://localhost:8000` (backend-orchestrator)  
**Executor:** `http://localhost:8001` (executor)  
**Method:** `POST /generate` — 8 tasks analogous to the public sample

---

## Summary

| # | Task | Original sample | Status | Code correct? | Notes |
|---|------|----------------|--------|---------------|-------|
| 1 | First element of array | Last element | `completed` | **Yes** | Correct logic, includes nil guard |
| 2 | Decrease counter by 1 | Increment counter | `aborted` | **No** | Used `#` (length) on a number instead of arithmetic |
| 3 | Remove null/empty keys | Clear specific keys | `aborted` | **No** | No code produced at all |
| 4 | ISO 8601 from DD.MM.YYYY + HH:MM:SS | ISO 8601 from YYYYMMDD + HHMMSS | `waiting_user_clarification` | **No** | Substring indices assume YYYYMMDD, not DD.MM.YYYY |
| 5 | Ensure object fields are arrays | Ensure items is always array | `aborted` | **No** | Returns input unchanged |
| 6 | Filter array by quantity > 5 | Filter by non-empty fields | `completed` | **No** | Checks `item.active` instead of `item.quantity > 5` |
| 7 | Extend code with cube variable | Extend code with square variable | `aborted` | **No** | Wrong key names; contract never converged |
| 8 | Unix timestamp → ISO 8601 | ISO 8601 → unix timestamp | `completed` | **Yes** | Uses `os.date`, concise and correct |

**Score: 2/8 tasks produced correct code (25%)**

---

## Detailed Results

### Task 1 — First element of array

**Prompt:** "Из полученного списка email получи первый элемент"

**Context:**
```json
{ "wf": { "vars": { "emails": ["alpha@example.com", "beta@example.com", "gamma@example.com"] } } }
```

**Status:** `completed`, iterations: 0

**Generated code:**
```lua
return (wf.vars.emails and #wf.vars.emails > 0) and wf.vars.emails[1] or nil
```

**Verdict:** Correct. Includes nil guard for empty/missing array.

---

### Task 2 — Decrease counter by 1

**Prompt:** "Уменьши значение переменной retry_count на 1"

**Context:**
```json
{ "wf": { "vars": { "retry_count": 10 } } }
```

**Status:** `aborted` (contract_regeneration_limit_exhausted), iterations: 32

**Generated code:**
```lua
return wf.vars.retry_count and #wf.vars.retry_count or 0
```

**Problem:** The pipeline confused `retry_count` (a number) with an array, using the `#` length operator on a number value. The correct code should be `return wf.vars.retry_count - 1`.

---

### Task 3 — Remove null/empty keys from objects

**Prompt:** "Удали все ключи из объектов массива, у которых значения null или пустая строка"

**Context:**
```json
{ "wf": { "vars": { "records": [
  {"name": "Alice", "phone": "", "email": "a@test.com", "fax": null},
  {"name": "Bob", "phone": "123", "email": "", "fax": null}
] } } }
```

**Status:** `aborted` (contract_regeneration_limit_exhausted), iterations: 30

**Generated code:** `null`

**Problem:** The pipeline could not produce any code. The contract never converged — likely because the task involves mutation (setting table fields to nil) which is hard to verify in a pure-output contract.

---

### Task 4 — ISO 8601 from DD.MM.YYYY + HH:MM:SS

**Prompt:** "Преобразуй дату из полей DATE_STR (DD.MM.YYYY) и TIME_STR (HH:MM:SS) в формат ISO 8601"

**Context:**
```json
{ "wf": { "vars": { "payload": { "DATE_STR": "25.12.2025", "TIME_STR": "14:30:00" } } } }
```

**Status:** `waiting_user_clarification`, iterations: 6

**Generated code (last attempt):**
```lua
local date_value = wf.vars.payload.DATE_STR
local time_value = wf.vars.payload.TIME_STR
if date_value == nil or time_value == nil then return nil end
local date_text = tostring(date_value)
local time_text = tostring(time_value)
local function safe_sub(text, start_index, finish_index, fallback)
  local slice = string.sub(text, start_index, math.min(finish_index, #text))
  return slice ~= '' and slice or fallback
end
local year = safe_sub(date_text, 1, 4, '0000')   -- BUG: should be 7-10
local month = safe_sub(date_text, 5, 6, '00')     -- BUG: should be 4-5
local day = safe_sub(date_text, 7, 8, '00')       -- BUG: should be 1-2
local hour = safe_sub(time_text, 1, 2, '00')
local minute = safe_sub(time_text, 3, 4, '00')
local second = safe_sub(time_text, 5, 6, '00')
return string.format('%s-%s-%sT%s:%s:%s.00000Z', year, month, day, hour, minute, second)
```

**Problem:** Substring indices for date are wrong — the code assumes YYYYMMDD (compact) but the input format is DD.MM.YYYY with dots as separators. The clarification loop (6 iterations) did not help; the pipeline kept asking for `existing_code`.

---

### Task 5 — Ensure fields are always arrays

**Prompt:** "Убедись что поле contacts в каждом элементе массива users всегда массив, даже если там один объект"

**Context:**
```json
{ "wf": { "vars": { "users": [
  {"id": 1, "contacts": [{"type": "email", "value": "a@b.com"}]},
  {"id": 2, "contacts": {"type": "phone", "value": "123"}}
] } } }
```

**Status:** `aborted` (contract_regeneration_limit_exhausted), iterations: 47

**Generated code:**
```lua
return wf.vars.users
```

**Problem:** The pipeline returned the input unchanged — it did not wrap `contacts` into an array when it's a single object. This is a direct analog of the reference task #5 (ensureArray), but the pipeline failed to produce the transformation.

---

### Task 6 — Filter array by numeric field

**Prompt:** "Отфильтруй элементы массива, оставив только те у которых quantity больше 5"

**Context:**
```json
{ "wf": { "vars": { "stock": [
  {"sku": "X1", "quantity": 3},
  {"sku": "X2", "quantity": 10},
  {"sku": "X3", "quantity": 7},
  {"sku": "X4", "quantity": 1}
] } } }
```

**Status:** `completed`, iterations: 0

**Generated code:**
```lua
local source = wf.vars.stock
if type(source) ~= 'table' then return nil end
local result = _utils.array.new()
for i = 1, #source do
  local item = source[i]
  if item and item.active then       -- BUG: should be item.quantity > 5
    result[#result + 1] = item
  end
end
_utils.array.markAsArray(result)
return result
```

**Problem:** The filter condition checks `item.active` instead of `item.quantity > 5`. The structure and use of `_utils.array` is correct, but the predicate is completely wrong.

---

### Task 7 — Extend existing code with cube variable

**Prompt:** "Добавь переменную с кубом числа"

**Existing code:**
```json
{ "num": "lua{return tonumber('3')}lua" }
```

**Status:** `aborted` (contract_regeneration_limit_exhausted), iterations: 33

**Generated code:**
```json
{ "num": "lua{return tonumber('3')}lua", "добавь": "lua{return tonumber('3')}lua" }
```

**Problem:** The new key is literally "добавь" (Russian for "add") instead of a meaningful variable name like "cubed". The value also duplicates `num` instead of computing the cube. The pipeline never converged on a proper contract.

---

### Task 8 — Unix timestamp to ISO 8601

**Prompt:** "Конвертируй unix timestamp из переменной ts в формат ISO 8601"

**Context:**
```json
{ "wf": { "initVariables": { "ts": 1697385600 } } }
```

**Status:** `completed`, iterations: 0

**Generated code:**
```lua
local value = wf.initVariables.ts
if type(value) ~= 'number' then return nil end
return os.date('!%Y-%m-%dT%H:%M:%SZ', value)
```

**Verdict:** Correct. Uses `os.date` with UTC format, includes type check. This is the reverse of reference task #8 and the pipeline handled it well.

---

## Observations

### What works well

1. **Simple extraction tasks** — Getting first/last element from an array with nil guards works on the first attempt.
2. **Direct library calls** — `os.date` for unix-to-ISO conversion is handled correctly and concisely.
3. **Array utilities** — `_utils.array.new()` and `_utils.array.markAsArray()` are used when appropriate.
4. **Clarification mechanism** — The API correctly identifies ambiguous cases and asks for clarification.

### Recurring problems

1. **Arithmetic on numeric variables** — The pipeline confuses numbers with arrays, using `#` (length operator) on numeric values. This happened in task 2 (decrement counter).

2. **Substring indices vs. format mismatch** — When the input format differs from what the reference examples assume (DD.MM.YYYY with dots vs. YYYYMMDD compact), the pipeline reuses the wrong indices from training data without adapting.

3. **Mutation/transform tasks fail** — Tasks that require in-place modification of tables (removing keys, ensuring array type) fail to produce code or produce identity transforms (`return input`).

4. **Filter predicates are hallucinated** — For filter tasks, the pipeline generates structurally correct loop code but invents the wrong predicate (e.g., `item.active` instead of `item.quantity > 5`).

5. **Code extension produces nonsense keys** — When extending existing code, the pipeline uses the prompt verb as the key name ("добавь") rather than deriving a meaningful variable name.

6. **Clarification loops** — The clarification mechanism can get stuck asking the same question repeatedly (task 4 asked for `existing_code` 3 times in a row despite the task being a new script).

7. **Contract budget exhaustion** — 4 out of 8 tasks hit `contract_regeneration_limit_exhausted`, suggesting the contract generation phase struggles with tasks that involve complex data transformations.

### Recommendations

- **Arithmetic expressions:** Add more training examples for simple arithmetic on `wf.vars` numeric fields (increment, decrement, multiply, etc.).
- **Date format parsing:** Ensure the pipeline reads the format description from the prompt, not just copies substring indices from examples.
- **Table mutation:** Add examples that use `rawset`/setting fields to nil, since the current sample set only covers key retention.
- **Predicate accuracy:** The filter predicate should be derived from the natural language description — validate generated predicates against the runtime payload.
- **Code extension keys:** When extending a binding map, derive variable names from semantics, not from the prompt verb.
- **Clarification loop guard:** Limit repeated identical clarification questions; after 2 identical questions, escalate or fall back to best-effort.