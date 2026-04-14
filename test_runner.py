#!/usr/bin/env python3
"""Runner for Lua pipeline tasks - public sample and custom tasks."""

import json
import uuid
from datetime import datetime, timezone
import httpx
from typing import Any

API_BASE = "http://localhost:8000"


def create_task_envelope(
    user_prompt: str,
    runtime_payload: dict[str, Any],
    existing_code: str | None = None,
    language: str = "ru",
    mode: str = "lowcode_binding"
) -> dict:
    """Create a TaskEnvelope compatible with the pipeline."""
    return {
        "task_id": str(uuid.uuid4()),
        "session_id": str(uuid.uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "language": language,
        "mode": mode,
        "user_prompt": user_prompt,
        "context": {
            "existing_code": existing_code,
            "runtime_payload": runtime_payload,
            "files": [],
            "clarification_history": []
        },
        "ui_settings": {
            "show_contract": True,
            "show_test_plan": True,
            "show_stage_summaries": True,
            "auto_execute_tests": True,
            "auto_repair": True,
            "enable_retrieval": True,
            "generate_md_explanation": False
        }
    }


def run_task(task: dict) -> dict:
    """Run a task through the pipeline."""
    try:
        response = httpx.post(
            f"{API_BASE}/jobs/run",
            json=task,
            timeout=300.0
        )
        response.raise_for_status()
        return response.json()
    except Exception as e:
        return {"error": str(e), "task_id": task.get("task_id")}


def get_job_history(job_id: str) -> dict:
    """Get job history including artifacts."""
    try:
        response = httpx.get(
            f"{API_BASE}/jobs/{job_id}/history",
            timeout=30.0
        )
        response.raise_for_status()
        return response.json()
    except Exception as e:
        return {"error": str(e)}


# ===== ПУБЛИЧНАЯ ВЫБОРКА (из файла) =====

def task_2_1_last_email():
    """2.1 Последний элемент массива - email."""
    return create_task_envelope(
        user_prompt="Из полученного списка email получи последний.",
        runtime_payload={
            "wf": {
                "vars": {
                    "emails": [
                        "user1@example.com",
                        "user2@example.com",
                        "user3@example.com"
                    ]
                }
            }
        }
    )


def task_2_2_try_counter():
    """2.2 Счетчик попыток."""
    return create_task_envelope(
        user_prompt="Увеличивай значение переменной try_count_n на каждой итерации",
        runtime_payload={
            "wf": {
                "vars": {
                    "try_count_n": 3
                }
            }
        }
    )


def task_2_3_clear_fields():
    """2.3 Очистка значений в переменных - ID, ENTITY_ID, CALL."""
    return create_task_envelope(
        user_prompt="Для полученных данных из предыдущего REST запроса очисти значения переменных ID, ENTITY_ID, CALL",
        runtime_payload={
            "wf": {
                "vars": {
                    "RESTbody": {
                        "result": [
                            {
                                "ID": 123,
                                "ENTITY_ID": 456,
                                "CALL": "example_call_1",
                                "OTHER_KEY_1": "value1",
                                "OTHER_KEY_2": "value2"
                            },
                            {
                                "ID": 789,
                                "ENTITY_ID": 101,
                                "CALL": "example_call_2",
                                "EXTRA_KEY_1": "value3",
                                "EXTRA_KEY_2": "value4"
                            }
                        ]
                    }
                }
            }
        }
    )


def task_2_4_iso8601():
    """2.4 Приведение времени к стандарту ISO 8601."""
    return create_task_envelope(
        user_prompt="Преобразуй время из формата 'YYYYMMDD' и 'HHMMSS' в строку в формате ISO 8601 с использованием Lua.",
        runtime_payload={
            "wf": {
                "vars": {
                    "json": {
                        "IDOC": {
                            "ZCDF_HEAD": {
                                "DATUM": "20231015",
                                "TIME": "153000"
                            }
                        }
                    }
                }
            }
        }
    )


def task_2_5_ensure_array():
    """2.5 Проверка типа данных - items всегда массив."""
    return create_task_envelope(
        user_prompt="Как преобразовать структуру данных так, чтобы все элементы items в ZCDF_PACKAGES всегда были представлены в виде массивов, даже если они изначально не являются массивами",
        runtime_payload={
            "wf": {
                "vars": {
                    "json": {
                        "IDOC": {
                            "ZCDF_HEAD": {
                                "ZCDF_PACKAGES": [
                                    {"items": [{"sku": "A"}, {"sku": "B"}]},
                                    {"items": {"sku": "C"}}
                                ]
                            }
                        }
                    }
                }
            }
        }
    )


def task_2_6_filter_discount():
    """2.6 Фильтрация элементов массива 1 - Discount/Markdown."""
    return create_task_envelope(
        user_prompt="Отфильтруй элементы из массива, чтобы включить только те, у которых есть значения в полях Discount или Markdown.",
        runtime_payload={
            "wf": {
                "vars": {
                    "parsedCsv": [
                        {"SKU": "A001", "Discount": "10%", "Markdown": ""},
                        {"SKU": "A002", "Discount": "", "Markdown": "5%"},
                        {"SKU": "A003", "Discount": None, "Markdown": None},
                        {"SKU": "A004", "Discount": "", "Markdown": ""}
                    ]
                }
            }
        }
    )


def task_2_7_square_number():
    """2.7 Дополнение существующего кода - квадрат числа."""
    return create_task_envelope(
        user_prompt="Добавь переменную с квадратом числа",
        runtime_payload={
            "wf": {
                "vars": {
                    "num": "lua{return tonumber('5')}lua"
                }
            }
        },
        existing_code='{"num": "lua{return tonumber(\'5\')}lua"}'
    )


def task_2_8_unix_time():
    """2.8 Конвертация времени в unix-формат."""
    return create_task_envelope(
        user_prompt="Конвертируй время в переменной recallTime в unix-формат.",
        runtime_payload={
            "wf": {
                "initVariables": {
                    "recallTime": "2023-10-15T15:30:00+00:00"
                }
            }
        }
    )


# ===== КАСТОМНЫЕ ЗАДАНИЯ =====

def custom_task_1_concat_names():
    """Кастомное: конкатенация строк - полное имя."""
    return create_task_envelope(
        user_prompt="Объедини firstName и lastName в полное имя через пробел",
        runtime_payload={
            "wf": {
                "vars": {
                    "firstName": "Иван",
                    "lastName": "Петров"
                }
            }
        }
    )


def custom_task_2_boolean_compare():
    """Кастомное: булево сравнение - проверка порога."""
    return create_task_envelope(
        user_prompt="Проверь, что score больше threshold и верни результат сравнения как boolean",
        runtime_payload={
            "wf": {
                "vars": {
                    "score": 85,
                    "threshold": 70
                }
            }
        }
    )


def custom_task_3_nested_sum():
    """Кастомное: агрегация по вложенным массивам."""
    return create_task_envelope(
        user_prompt="Посчитай сумму quantity по всем items во всех пакетах (packages)",
        runtime_payload={
            "wf": {
                "vars": {
                    "packages": [
                        {
                            "id": "PKG001",
                            "items": [
                                {"sku": "SKU001", "quantity": 5},
                                {"sku": "SKU002", "quantity": 3}
                            ]
                        },
                        {
                            "id": "PKG002",
                            "items": [
                                {"sku": "SKU003", "quantity": 10}
                            ]
                        }
                    ]
                }
            }
        }
    )


def custom_task_4_string_uppercase():
    """Кастомное: преобразование строк в верхний регистр."""
    return create_task_envelope(
        user_prompt="Преобразуй все строки в массиве names в верхний регистр",
        runtime_payload={
            "wf": {
                "vars": {
                    "names": ["alice", "bob", "charlie"]
                }
            }
        }
    )


def custom_task_5_filter_active():
    """Кастомное: фильтрация активных пользователей."""
    return create_task_envelope(
        user_prompt="Отфильтруй только активных пользователей из списка",
        runtime_payload={
            "wf": {
                "vars": {
                    "users": [
                        {"name": "Анна", "active": True},
                        {"name": "Борис", "active": False},
                        {"name": "Вика", "active": True}
                    ]
                }
            }
        }
    )


def custom_task_6_extract_domain():
    """Кастомное: извлечение домена из email."""
    return create_task_envelope(
        user_prompt="Извлеки домен (часть после @) из email-адреса",
        runtime_payload={
            "wf": {
                "vars": {
                    "email": "user@example.com"
                }
            }
        }
    )


def custom_task_7_group_by_category():
    """Кастомное: группировка товаров по категории."""
    return create_task_envelope(
        user_prompt="Сгруппируй товары по категории и посчитай количество товаров в каждой категории",
        runtime_payload={
            "wf": {
                "vars": {
                    "products": [
                        {"name": "Яблоко", "category": "Фрукты"},
                        {"name": "Морковь", "category": "Овощи"},
                        {"name": "Банан", "category": "Фрукты"},
                        {"name": "Картофель", "category": "Овощи"},
                        {"name": "Апельсин", "category": "Фрукты"}
                    ]
                }
            }
        }
    )


def custom_task_8_calculate_average():
    """Кастомное: расчет среднего значения."""
    return create_task_envelope(
        user_prompt="Рассчитай среднее значение из массива оценок (ratings)",
        runtime_payload={
            "wf": {
                "vars": {
                    "ratings": [4.5, 3.0, 5.0, 4.0, 3.5]
                }
            }
        }
    )


ALL_TASKS = {
    # Публичная выборка
    "2.1_last_email": task_2_1_last_email,
    "2.2_try_counter": task_2_2_try_counter,
    "2.3_clear_fields": task_2_3_clear_fields,
    "2.4_iso8601": task_2_4_iso8601,
    "2.5_ensure_array": task_2_5_ensure_array,
    "2.6_filter_discount": task_2_6_filter_discount,
    "2.7_square_number": task_2_7_square_number,
    "2.8_unix_time": task_2_8_unix_time,
    # Кастомные задания
    "custom_1_concat": custom_task_1_concat_names,
    "custom_2_boolean": custom_task_2_boolean_compare,
    "custom_3_nested_sum": custom_task_3_nested_sum,
    "custom_4_uppercase": custom_task_4_string_uppercase,
    "custom_5_filter_active": custom_task_5_filter_active,
    "custom_6_extract_domain": custom_task_6_extract_domain,
    "custom_7_group_by": custom_task_7_group_by_category,
    "custom_8_average": custom_task_8_calculate_average,
}


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python test_runner.py <task_name> [task_name2 ...]")
        print("Available tasks:")
        for name in ALL_TASKS:
            print(f"  - {name}")
        sys.exit(1)

    results = []
    for task_name in sys.argv[1:]:
        if task_name not in ALL_TASKS:
            print(f"Unknown task: {task_name}")
            continue

        print(f"\n{'='*60}")
        print(f"Running: {task_name}")
        print(f"{'='*60}")

        task = ALL_TASKS[task_name]()
        result = run_task(task)

        print(f"Job ID: {result.get('job_id')}")
        print(f"Status: {result.get('status')}")
        print(f"Stage: {result.get('current_stage')}")
        print(f"Iterations: {result.get('iteration_count')}")
        print(f"Stop Reason: {result.get('stop_reason')}")

        if result.get('stop_reason') == 'pipeline_completed':
            history = get_job_history(result['job_id'])
            artifacts = history.get('artifacts', [])
            for art in artifacts:
                if art.get('artifact_type') == 'code_candidate':
                    print("\nGenerated Code:")
                    payload = art.get('payload_json', {})
                    print(payload.get('code', 'N/A'))

        results.append({
            "task": task_name,
            "result": result
        })

    # Summary
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    for r in results:
        res = r['result']
        print(f"{r['task']}: {res.get('status')} ({res.get('stop_reason')}) - {res.get('iteration_count')} iterations")

    # Save results
    output_file = f"/home/t1lereasy/Workspace/Complicated/task-repo/test_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    print(f"\nResults saved to: {output_file}")
