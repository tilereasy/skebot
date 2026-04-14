2  
{
    "session": {
        "id": "3133bb3f-f2d1-4985-9353-724ca51e6ee1",
        "created_at": "2026-04-14T20:26:28.339948Z",
        "ui_settings_json": {
            "auto_execute_tests": true,
            "auto_repair": true,
            "enable_retrieval": true,
            "fast_mode": false,
            "generate_md_explanation": false,
            "show_contract": true,
            "show_stage_summaries": true,
            "show_test_plan": true
        }
    },
    "job": {
        "id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
        "session_id": "3133bb3f-f2d1-4985-9353-724ca51e6ee1",
        "status": "waiting_user_clarification",
        "current_stage": "user_clarification",
        "iteration_count": 3,
        "complexity_level": "medium",
        "created_at": "2026-04-14T20:26:28.346349Z",
        "updated_at": "2026-04-14T20:33:40.256755Z"
    },
    "artifacts": [
        {
            "id": "9b18c4a3-a33a-47af-9b88-3adaf128443b",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "clarification_request",
            "version": 1,
            "payload_json": {
                "asked_at": "2026-04-14T20:33:40.239890Z",
                "asked_by": "reviewer",
                "blocking": true,
                "clarification_id": "a6c1e786-9418-4065-bb87-120ed80ca1aa",
                "contract_version": 3,
                "questions": [
                    "Уточни ожидаемое поведение для кейсов, на которых pipeline зафиксировал стагнацию."
                ],
                "source_stage": "test_plan_generation",
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594"
            },
            "created_at": "2026-04-14T20:33:40.251328Z"
        },
        {
            "id": "7cdffb03-e5af-40b0-85c4-17ff744e0ddb",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "complexity_estimate",
            "version": 1,
            "payload_json": {
                "level": "medium",
                "max_code_repairs": 7,
                "max_contract_regenerations": 5,
                "max_test_regenerations": 5,
                "max_total_iterations": 20,
                "notes": "Есть вложенные object-структуры. Есть несоответствия контракта исходной задаче. Есть несколько входных источников. Есть обязательные edge cases, которые должны пройти через тест-план. Контракт потребует как минимум одну дополнительную итерацию.",
                "score": 50
            },
            "created_at": "2026-04-14T20:27:16.699615Z"
        },
        {
            "id": "6427e454-c318-4fe0-bf37-cb59701c6308",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "complexity_estimate",
            "version": 2,
            "payload_json": {
                "level": "medium",
                "max_code_repairs": 7,
                "max_contract_regenerations": 5,
                "max_test_regenerations": 5,
                "max_total_iterations": 20,
                "notes": "Есть вложенные object-структуры. Есть несоответствия контракта исходной задаче. Есть несколько входных источников. Есть обязательные edge cases, которые должны пройти через тест-план. Контракт потребует как минимум одну дополнительную итерацию.",
                "score": 50
            },
            "created_at": "2026-04-14T20:28:28.984735Z"
        },
        {
            "id": "5eb0283d-b0d1-4ee2-b522-feb1ca51c8d0",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "complexity_estimate",
            "version": 3,
            "payload_json": {
                "level": "medium",
                "max_code_repairs": 7,
                "max_contract_regenerations": 5,
                "max_test_regenerations": 5,
                "max_total_iterations": 20,
                "notes": "Есть вложенные object-структуры. Есть несоответствия контракта исходной задаче. Есть несколько входных источников. Есть обязательные edge cases, которые должны пройти через тест-план. Контракт потребует как минимум одну дополнительную итерацию.",
                "score": 50
            },
            "created_at": "2026-04-14T20:32:16.744664Z"
        },
        {
            "id": "d9f56607-db54-4787-bfa1-8693d315bddd",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract",
            "version": 1,
            "payload_json": {
                "acceptance_criteria": [
                    "Ответ соответствует задаче пользователя",
                    "Код синтаксически исполним в целевой среде",
                    "Выход оформлен в нужном формате"
                ],
                "clarification_questions": [],
                "constraints": [
                    "task_type:general_lowcode_task",
                    "use_direct_data_access",
                    "no_jsonpath",
                    "wrap_lua_in_jsonstring",
                    "prefer_minimal_solution",
                    "respect_lowcode_runtime",
                    "json_output_key:tryCountN",
                    "lua_shape:return_expression",
                    "lua_helpers:increment"
                ],
                "contract_id": "def5d9fa-7177-423e-a7c6-622033986fa3",
                "edge_cases": [
                    "Поле wf.vars.try_count_n отсутствует",
                    "Значение по пути wf.vars.try_count_n не соответствует типу number",
                    "Поле wf.vars отсутствует",
                    "Значение по пути wf.vars не соответствует типу object",
                    "Поле wf отсутствует",
                    "Значение по пути wf не соответствует типу object"
                ],
                "expected_behavior": [
                    "Считать tryCountN из wf.vars.try_count_n",
                    "Считать vars из wf.vars",
                    "Считать wf из wf",
                    "Вернуть результат в ключе tryCountN"
                ],
                "goal": "Увеличивай значение переменной try_count_n на каждой итерации",
                "incomplete_task": false,
                "inputs": [
                    {
                        "name": "tryCountN",
                        "path": "wf.vars.try_count_n",
                        "required": true,
                        "sample_value": 3,
                        "source": "wf.vars",
                        "type": "number"
                    },
                    {
                        "name": "vars",
                        "path": "wf.vars",
                        "required": true,
                        "sample_value": {
                            "try_count_n": 3
                        },
                        "source": "wf",
                        "type": "object"
                    },
                    {
                        "name": "wf",
                        "path": "wf",
                        "required": true,
                        "sample_value": {
                            "vars": {
                                "try_count_n": 3
                            }
                        },
                        "source": "wf",
                        "type": "object"
                    }
                ],
                "missing_information": [],
                "outputs": [
                    {
                        "format": "json_lua_binding",
                        "name": "tryCountN",
                        "value_type": "number"
                    }
                ],
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594",
                "version": 1
            },
            "created_at": "2026-04-14T20:26:53.313747Z"
        },
        {
            "id": "4add9a72-ee81-4452-a0a4-4a07d49a1508",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract",
            "version": 2,
            "payload_json": {
                "acceptance_criteria": [
                    "Ответ соответствует задаче пользователя",
                    "Код синтаксически исполним в целевой среде",
                    "Выход оформлен в нужном формате"
                ],
                "clarification_questions": [],
                "constraints": [
                    "task_type:general_lowcode_task",
                    "use_direct_data_access",
                    "no_jsonpath",
                    "wrap_lua_in_jsonstring",
                    "prefer_minimal_solution",
                    "respect_lowcode_runtime",
                    "json_output_key:tryCountN",
                    "lua_shape:return_expression",
                    "lua_helpers:increment"
                ],
                "contract_id": "ea778663-80e0-49a4-b512-aebb97f49ed6",
                "edge_cases": [
                    "Поле wf.vars.try_count_n отсутствует",
                    "Значение по пути wf.vars.try_count_n не соответствует типу number",
                    "Поле wf.vars отсутствует",
                    "Значение по пути wf.vars не соответствует типу object",
                    "Поле wf отсутствует",
                    "Значение по пути wf не соответствует типу object"
                ],
                "expected_behavior": [
                    "Считать tryCountN из wf.vars.try_count_n",
                    "Увеличить значение tryCountN на 1",
                    "Вернуть результат в ключе tryCountN"
                ],
                "goal": "Увеличивай значение переменной try_count_n на каждой итерации",
                "incomplete_task": false,
                "inputs": [
                    {
                        "name": "tryCountN",
                        "path": "wf.vars.try_count_n",
                        "required": true,
                        "sample_value": 3,
                        "source": "wf.vars",
                        "type": "number"
                    },
                    {
                        "name": "vars",
                        "path": "wf.vars",
                        "required": true,
                        "sample_value": {
                            "try_count_n": 3
                        },
                        "source": "wf",
                        "type": "object"
                    },
                    {
                        "name": "wf",
                        "path": "wf",
                        "required": true,
                        "sample_value": {
                            "vars": {
                                "try_count_n": 3
                            }
                        },
                        "source": "wf",
                        "type": "object"
                    }
                ],
                "missing_information": [],
                "outputs": [
                    {
                        "format": "json_lua_binding",
                        "name": "tryCountN",
                        "value_type": "number"
                    }
                ],
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594",
                "version": 2
            },
            "created_at": "2026-04-14T20:28:05.638805Z"
        },
        {
            "id": "32be3f39-8c61-438c-8416-be4861917a97",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract",
            "version": 3,
            "payload_json": {
                "acceptance_criteria": [
                    "Ответ соответствует задаче пользователя",
                    "Код синтаксически исполним в целевой среде",
                    "Выход оформлен в нужном формате"
                ],
                "clarification_questions": [],
                "constraints": [
                    "task_type:general_lowcode_task",
                    "use_direct_data_access",
                    "no_jsonpath",
                    "wrap_lua_in_jsonstring",
                    "prefer_minimal_solution",
                    "respect_lowcode_runtime",
                    "json_output_key:tryCountN",
                    "lua_shape:return_expression",
                    "lua_helpers:increment"
                ],
                "contract_id": "00c646c4-3615-4c89-a2bb-7b871598e41e",
                "edge_cases": [
                    "Поле wf.vars.try_count_n отсутствует",
                    "Значение по пути wf.vars.try_count_n не соответствует типу number",
                    "Поле wf.vars отсутствует",
                    "Значение по пути wf.vars не соответствует типу object",
                    "Поле wf отсутствует",
                    "Значение по пути wf не соответствует типу object"
                ],
                "expected_behavior": [
                    "Считать tryCountN из wf.vars.try_count_n",
                    "Увеличить значение tryCountN на 1",
                    "Вернуть результат в ключе tryCountN"
                ],
                "goal": "Увеличивай значение переменной try_count_n на каждой итерации",
                "incomplete_task": false,
                "inputs": [
                    {
                        "name": "tryCountN",
                        "path": "wf.vars.try_count_n",
                        "required": true,
                        "sample_value": 3,
                        "source": "wf.vars",
                        "type": "number"
                    },
                    {
                        "name": "vars",
                        "path": "wf.vars",
                        "required": true,
                        "sample_value": {
                            "try_count_n": 3
                        },
                        "source": "wf",
                        "type": "object"
                    },
                    {
                        "name": "wf",
                        "path": "wf",
                        "required": true,
                        "sample_value": {
                            "vars": {
                                "try_count_n": 3
                            }
                        },
                        "source": "wf",
                        "type": "object"
                    }
                ],
                "missing_information": [],
                "outputs": [
                    {
                        "format": "json_lua_binding",
                        "name": "tryCountN",
                        "value_type": "number"
                    }
                ],
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594",
                "version": 3
            },
            "created_at": "2026-04-14T20:31:53.357799Z"
        },
        {
            "id": "59473342-7127-43b6-bb2f-12c202224e84",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract_review_decision",
            "version": 1,
            "payload_json": {
                "artifact_type": "contract",
                "artifact_version": 1,
                "clarification_questions": [],
                "decision": "regenerate",
                "hallucinated_requirements": [],
                "missing_requirements": [
                    "В контракте потеряно требование stateful update."
                ],
                "needs_user_clarification": false,
                "reason_codes": [
                    "missing_stateful_requirement"
                ],
                "review_id": "38a5310a-825d-4f29-948c-10a747225a85",
                "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:27:16.694497Z"
        },
        {
            "id": "23294d67-c647-4f07-9ce0-7ff017053465",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract_review_decision",
            "version": 2,
            "payload_json": {
                "artifact_type": "contract",
                "artifact_version": 2,
                "clarification_questions": [],
                "decision": "regenerate",
                "hallucinated_requirements": [],
                "missing_requirements": [
                    "В контракте потеряно требование stateful update."
                ],
                "needs_user_clarification": false,
                "reason_codes": [
                    "missing_stateful_requirement"
                ],
                "review_id": "a8c9bbe9-2df9-4a01-ade0-920fb95fbd09",
                "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:28:28.979541Z"
        },
        {
            "id": "02f476e9-c949-4d1b-ae0f-c01bec683ef8",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "contract_review_decision",
            "version": 3,
            "payload_json": {
                "artifact_type": "contract",
                "artifact_version": 3,
                "clarification_questions": [],
                "decision": "regenerate",
                "hallucinated_requirements": [],
                "missing_requirements": [
                    "В контракте потеряно требование stateful update."
                ],
                "needs_user_clarification": false,
                "reason_codes": [
                    "missing_stateful_requirement"
                ],
                "review_id": "b06fd63b-cc21-4445-8581-99b77c0b3ba3",
                "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:32:16.740056Z"
        },
        {
            "id": "ecdd3ff5-b84b-4b00-b82b-293379421116",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "regeneration_brief",
            "version": 1,
            "payload_json": {
                "artifact_fingerprint": "430b4086de2398a13f902d5ba3a199446973fef917fcca9211c73cd8ce044faf",
                "clarification_questions": [],
                "do_not_repeat": [],
                "hallucinated_requirements": [],
                "missing_requirements": [
                    "В контракте потеряно требование stateful update."
                ],
                "reason_codes": [
                    "missing_stateful_requirement"
                ],
                "regeneration_brief_id": "cbf123d4-fc10-4053-a82a-9cf588acb0fc",
                "required_changes": [
                    "В контракте потеряно требование stateful update."
                ],
                "review_fingerprint": "e17a02ca63d7aa1dafbfd7388ad25cb86f4d4d2e12c4e66c2f16a1539d7ccee4",
                "source_stage": "contract_review",
                "strategy_level": 1,
                "target_artifact_type": "contract",
                "target_artifact_version": 1,
                "trigger_review_id": "38a5310a-825d-4f29-948c-10a747225a85",
                "version": 1,
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:27:16.715561Z"
        },
        {
            "id": "f8145d84-3749-4847-9258-9c702d680fd9",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "regeneration_brief",
            "version": 2,
            "payload_json": {
                "artifact_fingerprint": "b26cd5b9dce491373aef7f7868d2b04c4c324e068f215f7ddf0a7d74b12cb5f7",
                "clarification_questions": [],
                "do_not_repeat": [
                    "Case TP-006 не содержит исполнимый input_setup."
                ],
                "hallucinated_requirements": [],
                "missing_requirements": [],
                "reason_codes": [
                    "non_executable_input_setup"
                ],
                "regeneration_brief_id": "b2724d8e-d401-4613-8263-8910c740fb4a",
                "required_changes": [
                    "Case TP-006 не содержит исполнимый input_setup."
                ],
                "review_fingerprint": "50e223c41dcf6ab425a05afc8c5ddb1e262a85e42002b6e70d35bdd642e7848f",
                "source_stage": "test_review",
                "strategy_level": 1,
                "target_artifact_type": "test_plan",
                "target_artifact_version": 1,
                "trigger_review_id": "e28d6167-2597-4617-b7db-097d23b6693d",
                "version": 2,
                "weakened_requirements": [
                    "Case TP-006 не содержит исполнимый input_setup."
                ]
            },
            "created_at": "2026-04-14T20:29:40.238985Z"
        },
        {
            "id": "6aa9a9c0-cb8a-4c44-8d4b-dba75ca422f5",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "task_envelope",
            "version": 1,
            "payload_json": {
                "context": {
                    "clarification_history": [],
                    "existing_code": null,
                    "files": [],
                    "runtime_payload": {
                        "wf": {
                            "vars": {
                                "try_count_n": 3
                            }
                        }
                    }
                },
                "created_at": "2026-04-14T20:26:28.339948Z",
                "language": "ru",
                "mode": "lowcode_binding",
                "session_id": "3133bb3f-f2d1-4985-9353-724ca51e6ee1",
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594",
                "ui_settings": {
                    "auto_execute_tests": true,
                    "auto_repair": true,
                    "enable_retrieval": true,
                    "fast_mode": false,
                    "generate_md_explanation": false,
                    "show_contract": true,
                    "show_stage_summaries": true,
                    "show_test_plan": true
                },
                "user_prompt": "Увеличивай значение переменной try_count_n на каждой итерации"
            },
            "created_at": "2026-04-14T20:26:28.351171Z"
        },
        {
            "id": "4c41dadd-f807-4978-aca3-ca7f475c8205",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "test_plan",
            "version": 1,
            "payload_json": {
                "cases": [
                    {
                        "case_id": "TP-001",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "value_type": "number"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "happy",
                        "oracle_type": "type_shape_validation",
                        "priority": "high",
                        "purpose": "Проверить, что увеличивай значение переменной try_count_n на каждой итерации",
                        "title": "Базовый happy path"
                    },
                    {
                        "case_id": "TP-002",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {}
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars.try_count_n отсутствует",
                        "title": "Поле wf.vars.try_count_n отсутствует"
                    },
                    {
                        "case_id": "TP-003",
                        "expected_observable": {
                            "expected_input_type": "number",
                            "input_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": "not-a-number"
                                }
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars.try_count_n не соответствует типу number",
                        "title": "Значение по пути wf.vars.try_count_n не соответствует типу number"
                    },
                    {
                        "case_id": "TP-004",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {}
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars отсутствует",
                        "title": "Поле wf.vars отсутствует"
                    },
                    {
                        "case_id": "TP-005",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": "wrong-type"
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars не соответствует типу object",
                        "title": "Значение по пути wf.vars не соответствует типу object"
                    },
                    {
                        "case_id": "TP-006",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {},
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf отсутствует",
                        "title": "Поле wf отсутствует"
                    },
                    {
                        "case_id": "TP-007",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": "wrong-type"
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf не соответствует типу object",
                        "title": "Значение по пути wf не соответствует типу object"
                    },
                    {
                        "case_id": "TP-008",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "task_type": "general_lowcode_task"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "format_validation",
                        "priority": "high",
                        "purpose": "Проверить форматирование результата и output binding",
                        "title": "Формат выхода соответствует контракту"
                    },
                    {
                        "case_id": "TP-009",
                        "expected_observable": {
                            "output_key": "tryCountN",
                            "same_input_same_output": true
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "idempotency_check",
                        "priority": "medium",
                        "purpose": "Проверить идемпотентность на одинаковом входе для pure-преобразования",
                        "title": "Повторный запуск дает тот же observable result"
                    }
                ],
                "contract_id": "ea778663-80e0-49a4-b512-aebb97f49ed6",
                "coverage_summary": {
                    "edge_cases": true,
                    "happy_path": true,
                    "negative_cases": true
                },
                "test_plan_id": "ef1a9dcd-fcfc-4c9d-836c-5da9fed2b186",
                "version": 1
            },
            "created_at": "2026-04-14T20:29:05.348358Z"
        },
        {
            "id": "d67b014d-da7c-4bc3-9cae-a03351e6dc62",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "test_plan",
            "version": 2,
            "payload_json": {
                "cases": [
                    {
                        "case_id": "TP-001",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "value_type": "number"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "happy",
                        "oracle_type": "type_shape_validation",
                        "priority": "high",
                        "purpose": "Проверить, что увеличивай значение переменной try_count_n на каждой итерации",
                        "title": "Базовый happy path"
                    },
                    {
                        "case_id": "TP-002",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {}
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars.try_count_n отсутствует",
                        "title": "Поле wf.vars.try_count_n отсутствует"
                    },
                    {
                        "case_id": "TP-003",
                        "expected_observable": {
                            "expected_input_type": "number",
                            "input_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": "not-a-number"
                                }
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars.try_count_n не соответствует типу number",
                        "title": "Значение по пути wf.vars.try_count_n не соответствует типу number"
                    },
                    {
                        "case_id": "TP-004",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {}
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars отсутствует",
                        "title": "Поле wf.vars отсутствует"
                    },
                    {
                        "case_id": "TP-005",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": "wrong-type"
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars не соответствует типу object",
                        "title": "Значение по пути wf.vars не соответствует типу object"
                    },
                    {
                        "case_id": "TP-006",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {},
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf отсутствует",
                        "title": "Поле wf отсутствует"
                    },
                    {
                        "case_id": "TP-007",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": "wrong-type"
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf не соответствует типу object",
                        "title": "Значение по пути wf не соответствует типу object"
                    },
                    {
                        "case_id": "TP-008",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "task_type": "general_lowcode_task"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "format_validation",
                        "priority": "high",
                        "purpose": "Проверить форматирование результата и output binding",
                        "title": "Формат выхода соответствует контракту"
                    },
                    {
                        "case_id": "TP-009",
                        "expected_observable": {
                            "output_key": "tryCountN",
                            "same_input_same_output": true
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "idempotency_check",
                        "priority": "medium",
                        "purpose": "Проверить идемпотентность на одинаковом входе для pure-преобразования",
                        "title": "Повторный запуск дает тот же observable result"
                    }
                ],
                "contract_id": "ea778663-80e0-49a4-b512-aebb97f49ed6",
                "coverage_summary": {
                    "edge_cases": true,
                    "happy_path": true,
                    "negative_cases": true
                },
                "test_plan_id": "516d056d-006c-438e-8185-7595147f3908",
                "version": 2
            },
            "created_at": "2026-04-14T20:31:04.660385Z"
        },
        {
            "id": "01737307-49ee-4f54-a023-b7f8a918c2b9",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "test_plan",
            "version": 3,
            "payload_json": {
                "cases": [
                    {
                        "case_id": "TP-001",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "value_type": "number"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "happy",
                        "oracle_type": "type_shape_validation",
                        "priority": "high",
                        "purpose": "Проверить, что увеличивай значение переменной try_count_n на каждой итерации",
                        "title": "Базовый happy path"
                    },
                    {
                        "case_id": "TP-002",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {}
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars.try_count_n отсутствует",
                        "title": "Поле wf.vars.try_count_n отсутствует"
                    },
                    {
                        "case_id": "TP-003",
                        "expected_observable": {
                            "expected_input_type": "number",
                            "input_path": "wf.vars.try_count_n",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": "not-a-number"
                                }
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars.try_count_n не соответствует типу number",
                        "title": "Значение по пути wf.vars.try_count_n не соответствует типу number"
                    },
                    {
                        "case_id": "TP-004",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {}
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars отсутствует",
                        "title": "Поле wf.vars отсутствует"
                    },
                    {
                        "case_id": "TP-005",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf.vars",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": "wrong-type"
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars не соответствует типу object",
                        "title": "Значение по пути wf.vars не соответствует типу object"
                    },
                    {
                        "case_id": "TP-006",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {},
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf отсутствует",
                        "title": "Поле wf отсутствует"
                    },
                    {
                        "case_id": "TP-007",
                        "expected_observable": {
                            "expected_input_type": "object",
                            "input_path": "wf",
                            "output_key": "tryCountN"
                        },
                        "input_setup": {
                            "wf": "wrong-type"
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf не соответствует типу object",
                        "title": "Значение по пути wf не соответствует типу object"
                    },
                    {
                        "case_id": "TP-008",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "tryCountN",
                            "task_type": "general_lowcode_task"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "format_validation",
                        "priority": "high",
                        "purpose": "Проверить форматирование результата и output binding",
                        "title": "Формат выхода соответствует контракту"
                    },
                    {
                        "case_id": "TP-009",
                        "expected_observable": {
                            "output_key": "tryCountN",
                            "same_input_same_output": true
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "try_count_n": 3
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "idempotency_check",
                        "priority": "medium",
                        "purpose": "Проверить идемпотентность на одинаковом входе для pure-преобразования",
                        "title": "Повторный запуск дает тот же observable result"
                    }
                ],
                "contract_id": "00c646c4-3615-4c89-a2bb-7b871598e41e",
                "coverage_summary": {
                    "edge_cases": true,
                    "happy_path": true,
                    "negative_cases": true
                },
                "test_plan_id": "bccd3cbc-e616-4477-861f-a0b50fbb362e",
                "version": 3
            },
            "created_at": "2026-04-14T20:33:40.223357Z"
        },
        {
            "id": "e5ef0ad1-f1ac-4769-b111-3d512088c210",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "artifact_type": "test_plan_review_decision",
            "version": 1,
            "payload_json": {
                "artifact_type": "test_plan",
                "artifact_version": 1,
                "clarification_questions": [],
                "decision": "regenerate",
                "hallucinated_requirements": [],
                "missing_requirements": [],
                "needs_user_clarification": false,
                "reason_codes": [
                    "non_executable_input_setup"
                ],
                "review_id": "e28d6167-2597-4617-b7db-097d23b6693d",
                "summary": "План тестов нужно перегенерировать: Case TP-006 не содержит исполнимый input_setup.",
                "weakened_requirements": [
                    "Case TP-006 не содержит исполнимый input_setup."
                ]
            },
            "created_at": "2026-04-14T20:29:40.223512Z"
        }
    ],
    "events": [
        {
            "id": "2a68181a-a35e-4d1c-8511-996f482d74c2",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "task_intake",
            "status": "completed",
            "summary": "Создан новый job для пользовательской задачи",
            "payload_json": {
                "session_id": "3133bb3f-f2d1-4985-9353-724ca51e6ee1",
                "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594"
            },
            "created_at": "2026-04-14T20:26:28.339948Z"
        },
        {
            "id": "e7522a37-4cad-4930-b065-3a6434957f95",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "pending",
            "summary": "Job поставлен в очередь на построение контракта",
            "payload_json": null,
            "created_at": "2026-04-14T20:26:28.366360Z"
        },
        {
            "id": "0a11367d-9ef4-4dab-a69a-5ea85db85f8b",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Builder",
            "payload_json": {},
            "created_at": "2026-04-14T20:26:28.402905Z"
        },
        {
            "id": "a6812a4c-4c59-46f6-ab40-3bef15b11d2c",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "completed",
            "summary": "Contract Builder сформировал формальный контракт",
            "payload_json": {
                "contract_id": "def5d9fa-7177-423e-a7c6-622033986fa3",
                "version": 1
            },
            "created_at": "2026-04-14T20:26:53.321290Z"
        },
        {
            "id": "bc06ef0c-85ac-45e7-9956-b8fa314d80ac",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "pending",
            "summary": "Контракт собран, переход к Contract Reviewer",
            "payload_json": {
                "contract_id": "def5d9fa-7177-423e-a7c6-622033986fa3",
                "contract_version": 1
            },
            "created_at": "2026-04-14T20:26:53.329880Z"
        },
        {
            "id": "92c0f2c0-a57f-4ab7-a133-87714dda3d0a",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:26:53.339441Z"
        },
        {
            "id": "b252e520-d238-4d11-8266-e3cc1248b64d",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "completed",
            "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
            "payload_json": {
                "clarification_id": null,
                "complexity_level": "medium",
                "decision": "regenerate",
                "review_id": "38a5310a-825d-4f29-948c-10a747225a85"
            },
            "created_at": "2026-04-14T20:27:16.704587Z"
        },
        {
            "id": "dfe5daee-aa27-44bc-99be-a53f2f764b87",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "pending",
            "summary": "Reviewer запросил перегенерацию контракта",
            "payload_json": {
                "artifact_fingerprint": "430b4086de2398a13f902d5ba3a199446973fef917fcca9211c73cd8ce044faf",
                "contract_version": 1,
                "loop_kind": "contract_regeneration",
                "regeneration_brief_id": "cbf123d4-fc10-4053-a82a-9cf588acb0fc",
                "review_fingerprint": "e17a02ca63d7aa1dafbfd7388ad25cb86f4d4d2e12c4e66c2f16a1539d7ccee4",
                "review_id": "38a5310a-825d-4f29-948c-10a747225a85",
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:27:16.728437Z"
        },
        {
            "id": "631b52f7-5f8e-4f29-a425-57c714e7c312",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Builder",
            "payload_json": {},
            "created_at": "2026-04-14T20:27:16.737759Z"
        },
        {
            "id": "97b094c1-85ce-4098-a6e5-c2f0776207bc",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "completed",
            "summary": "Contract Builder сформировал формальный контракт",
            "payload_json": {
                "contract_id": "ea778663-80e0-49a4-b512-aebb97f49ed6",
                "version": 2
            },
            "created_at": "2026-04-14T20:28:05.644750Z"
        },
        {
            "id": "fb0ed986-6fd3-4590-afe8-a3d9f16f273c",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "pending",
            "summary": "Контракт собран, переход к Contract Reviewer",
            "payload_json": {
                "contract_id": "ea778663-80e0-49a4-b512-aebb97f49ed6",
                "contract_version": 2
            },
            "created_at": "2026-04-14T20:28:05.653756Z"
        },
        {
            "id": "ef4a89a3-2c35-4495-94d9-9dc97c584195",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:28:05.663652Z"
        },
        {
            "id": "4bf1af57-8486-479f-a66c-2f68fee19bf7",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "completed",
            "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
            "payload_json": {
                "clarification_id": null,
                "complexity_level": "medium",
                "decision": "regenerate",
                "review_id": "a8c9bbe9-2df9-4a01-ade0-920fb95fbd09"
            },
            "created_at": "2026-04-14T20:28:28.989963Z"
        },
        {
            "id": "c50517a1-9d14-4c19-8068-7288f9be9180",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "pending",
            "summary": "Contract review loop guard: reviewer повторил тот же rejection — принудительный approve",
            "payload_json": {
                "review_id": "a8c9bbe9-2df9-4a01-ade0-920fb95fbd09",
                "source": "contract_review_loop_guard"
            },
            "created_at": "2026-04-14T20:28:29.002888Z"
        },
        {
            "id": "d450f048-55be-4c56-8875-47314f0a769f",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Planner",
            "payload_json": {},
            "created_at": "2026-04-14T20:28:29.012210Z"
        },
        {
            "id": "f92dead7-5a66-4fbb-83f8-553199371deb",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "completed",
            "summary": "Test Planner сформировал план тестов по контракту",
            "payload_json": {
                "test_plan_id": "ef1a9dcd-fcfc-4c9d-836c-5da9fed2b186",
                "version": 1
            },
            "created_at": "2026-04-14T20:29:05.354663Z"
        },
        {
            "id": "23f63ef5-2cc7-42ba-8940-22e381877e08",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_review",
            "status": "pending",
            "summary": "План тестов собран, переход к Test Plan Reviewer",
            "payload_json": {
                "test_plan_id": "ef1a9dcd-fcfc-4c9d-836c-5da9fed2b186",
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:29:05.363177Z"
        },
        {
            "id": "ca4b4d92-7b71-4498-8cb2-cde360728835",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Plan Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:29:05.373214Z"
        },
        {
            "id": "c305a2ee-322d-4836-959e-075fd6e9ae00",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_review",
            "status": "pending",
            "summary": "План тестов нужно перегенерировать: Case TP-006 не содержит исполнимый input_setup.",
            "payload_json": {
                "clarification_id": null,
                "decision": "regenerate",
                "review_id": "e28d6167-2597-4617-b7db-097d23b6693d",
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:29:40.229136Z"
        },
        {
            "id": "edf76fba-b281-4ccf-93c5-d7661a341177",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "pending",
            "summary": "Reviewer запросил перегенерацию плана тестов",
            "payload_json": {
                "artifact_fingerprint": "b26cd5b9dce491373aef7f7868d2b04c4c324e068f215f7ddf0a7d74b12cb5f7",
                "loop_kind": "test_regeneration",
                "regeneration_brief_id": "b2724d8e-d401-4613-8263-8910c740fb4a",
                "review_fingerprint": "50e223c41dcf6ab425a05afc8c5ddb1e262a85e42002b6e70d35bdd642e7848f",
                "review_id": "e28d6167-2597-4617-b7db-097d23b6693d",
                "strategy_level": 1,
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:29:40.252284Z"
        },
        {
            "id": "3d038a6b-3a62-4147-b361-b4af5fac1773",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Planner",
            "payload_json": {},
            "created_at": "2026-04-14T20:29:40.264101Z"
        },
        {
            "id": "65634bc2-06b0-493f-ae3f-91d0bc45ceea",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "completed",
            "summary": "Test Planner сформировал план тестов по контракту",
            "payload_json": {
                "test_plan_id": "516d056d-006c-438e-8185-7595147f3908",
                "version": 2
            },
            "created_at": "2026-04-14T20:31:04.666532Z"
        },
        {
            "id": "6b548b3c-7438-4de5-833c-9956bf6fc7a3",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "pending",
            "summary": "Тест-план не изменился (no_progress), эскалация к Contract Builder по test_regeneration бюджету",
            "payload_json": {
                "artifact_fingerprint": "b26cd5b9dce491373aef7f7868d2b04c4c324e068f215f7ddf0a7d74b12cb5f7",
                "loop_kind": "test_regeneration",
                "review_fingerprint": "50e223c41dcf6ab425a05afc8c5ddb1e262a85e42002b6e70d35bdd642e7848f",
                "source": "no_progress_guard",
                "test_plan_version": 2
            },
            "created_at": "2026-04-14T20:31:04.684488Z"
        },
        {
            "id": "0326af2a-c64a-4caf-bb26-baa10587e4c1",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Builder",
            "payload_json": {},
            "created_at": "2026-04-14T20:31:04.693593Z"
        },
        {
            "id": "9a9ba302-a3a0-4d6a-b596-a45b1d8f7db5",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_build",
            "status": "completed",
            "summary": "Contract Builder сформировал формальный контракт",
            "payload_json": {
                "contract_id": "00c646c4-3615-4c89-a2bb-7b871598e41e",
                "version": 3
            },
            "created_at": "2026-04-14T20:31:53.363968Z"
        },
        {
            "id": "8135d833-b62a-46cb-9ac3-44f1694db143",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "pending",
            "summary": "Контракт собран, переход к Contract Reviewer",
            "payload_json": {
                "contract_id": "00c646c4-3615-4c89-a2bb-7b871598e41e",
                "contract_version": 3
            },
            "created_at": "2026-04-14T20:31:53.373942Z"
        },
        {
            "id": "7c10d993-2555-44a6-9f7e-0e49c5e4a14e",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:31:53.384551Z"
        },
        {
            "id": "9e2bb4b0-ffda-4977-b76e-96c26903a5ef",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "contract_review",
            "status": "completed",
            "summary": "Контракт нужно перегенерировать: В контракте потеряно требование stateful update.",
            "payload_json": {
                "clarification_id": null,
                "complexity_level": "medium",
                "decision": "regenerate",
                "review_id": "b06fd63b-cc21-4445-8581-99b77c0b3ba3"
            },
            "created_at": "2026-04-14T20:32:16.750932Z"
        },
        {
            "id": "46182895-d1ec-48b7-bc43-4abe2ef6a2f4",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "pending",
            "summary": "Contract review loop guard: reviewer повторил тот же rejection — принудительный approve",
            "payload_json": {
                "review_id": "b06fd63b-cc21-4445-8581-99b77c0b3ba3",
                "source": "contract_review_loop_guard"
            },
            "created_at": "2026-04-14T20:32:16.764557Z"
        },
        {
            "id": "6bfcc84c-53e9-4eef-b1d0-1cf2587b7689",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Planner",
            "payload_json": {},
            "created_at": "2026-04-14T20:32:16.774307Z"
        },
        {
            "id": "ceab06bf-d8e7-44bc-a5c6-21ebd79394fa",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "test_plan_generation",
            "status": "completed",
            "summary": "Test Planner сформировал план тестов по контракту",
            "payload_json": {
                "test_plan_id": "bccd3cbc-e616-4477-861f-a0b50fbb362e",
                "version": 3
            },
            "created_at": "2026-04-14T20:33:40.229386Z"
        },
        {
            "id": "60ba57fa-32b8-42cb-954f-585fd485c079",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "stage": "user_clarification",
            "status": "waiting_user_clarification",
            "summary": "Test plan стагнирует после смены контракта — pipeline запрашивает уточнения",
            "payload_json": {
                "clarification_id": "a6c1e786-9418-4065-bb87-120ed80ca1aa",
                "source": "test_plan_stagnation_guard"
            },
            "created_at": "2026-04-14T20:33:40.260462Z"
        }
    ],
    "execution_runs": [],
    "retrieval_hits": [],
    "clarifications": [
        {
            "id": "a6c1e786-9418-4065-bb87-120ed80ca1aa",
            "job_id": "18d24c9e-67a6-4b8a-bad0-0287909a294f",
            "task_id": "1038fa93-4110-4794-ac1f-39dd9b4db594",
            "contract_version": 3,
            "source_stage": "test_plan_generation",
            "blocking": true,
            "status": "pending",
            "created_at": "2026-04-14T20:33:40.239890Z",
            "updated_at": "2026-04-14T20:33:40.239890Z",
            "entries": [
                {
                    "id": "7dece76e-cf0e-4b54-9d96-839049a74041",
                    "clarification_id": "a6c1e786-9418-4065-bb87-120ed80ca1aa",
                    "question_index": 0,
                    "question": "Уточни ожидаемое поведение для кейсов, на которых pipeline зафиксировал стагнацию.",
                    "answer": null,
                    "asked_by": "reviewer",
                    "asked_at": "2026-04-14T20:33:40.239890Z",
                    "answered_by": null,
                    "answered_at": null
                }
            ]
        }
    ]
}  
  
  
  
  
  
  
  
2.3 
{
    "session": {
        "id": "f0e6a5d3-744e-4c13-9689-ceb19699ba4c",
        "created_at": "2026-04-14T20:37:23.662278Z",
        "ui_settings_json": {
            "auto_execute_tests": true,
            "auto_repair": true,
            "enable_retrieval": true,
            "fast_mode": false,
            "generate_md_explanation": false,
            "show_contract": true,
            "show_stage_summaries": true,
            "show_test_plan": true
        }
    },
    "job": {
        "id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
        "session_id": "f0e6a5d3-744e-4c13-9689-ceb19699ba4c",
        "status": "in_progress",
        "current_stage": "test_plan_generation",
        "iteration_count": 6,
        "complexity_level": "medium",
        "created_at": "2026-04-14T20:37:23.669506Z",
        "updated_at": "2026-04-14T20:41:51.536465Z"
    },
    "artifacts": [
        {
            "id": "c3c2a483-77c8-424f-afa2-fa1b77e4a738",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 1,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{lua\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = _utils.array.new()\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    local projected = {}\\n    projected['ID'] = item['ID']\\n    projected['ENTITY_ID'] = item['ENTITY_ID']\\n    projected['CALL'] = item['CALL']\\n    result[#result + 1] = projected\\n  end\\nend\\n_utils.array.markAsArray(result)\\nreturn result\\nlua}lua\"}",
                "code_candidate_id": "e2a704ac-b431-4572-af7d-55d049592365",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "contract",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 1
            },
            "created_at": "2026-04-14T20:39:44.530848Z"
        },
        {
            "id": "ec281523-b538-4bc1-8591-467dc026f0fd",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 2,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\nlua\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = _utils.array.new()\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    local projected = {}\\n    projected['ID'] = item['ID']\\n    projected['ENTITY_ID'] = item['ENTITY_ID']\\n    projected['CALL'] = item['CALL']\\n    result[#result + 1] = projected\\n  end\\nend\\n_utils.array.markAsArray(result)\\nreturn result\\nlua}lua\"}",
                "code_candidate_id": "80f94f77-f908-4650-b283-6348d38b68d7",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "repair_brief",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 2
            },
            "created_at": "2026-04-14T20:40:18.889061Z"
        },
        {
            "id": "9997d33b-2d24-4ae1-a139-970713a77f61",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 3,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{local source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}",
                "code_candidate_id": "b9f55545-aeeb-4ae9-a04c-21cbbf97db6f",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "repair_brief",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 3
            },
            "created_at": "2026-04-14T20:40:43.795133Z"
        },
        {
            "id": "8eefb43e-5cbc-4e98-8ffb-c16675cf725d",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 4,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}",
                "code_candidate_id": "27781708-cdac-4c9d-80d8-6b6f76c3f1d1",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "repair_brief",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 4
            },
            "created_at": "2026-04-14T20:41:06.060303Z"
        },
        {
            "id": "77e47af6-11e4-48d7-8cdb-7ad607b4c915",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 5,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\n-- binding key: cleanedResult\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}",
                "code_candidate_id": "6546e9a7-e520-4e5a-9f97-0f496a033f7e",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "repair_brief",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 5
            },
            "created_at": "2026-04-14T20:41:28.968377Z"
        },
        {
            "id": "78a1d31c-750e-4b3e-8aab-7030b4b693db",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_candidate",
            "version": 6,
            "payload_json": {
                "code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}",
                "code_candidate_id": "19e2f9c5-214d-44e7-8170-09452293a3e9",
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "created_from": "repair_brief",
                "interface_summary": {
                    "output_binding_keys": [
                        "cleanedResult"
                    ]
                },
                "mode": "lowcode_binding",
                "no_repair_applied": false,
                "retrieval_refs": [],
                "version": 6
            },
            "created_at": "2026-04-14T20:41:51.423402Z"
        },
        {
            "id": "45027bb0-ccdc-4b74-adf6-f05b6394330a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_edit_context",
            "version": 1,
            "payload_json": {
                "allowed_change_areas": [
                    "lua body for key cleanedResult"
                ],
                "original_code": "{\"cleanedResult\":\"lua{lua\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = _utils.array.new()\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    local projected = {}\\n    projected['ID'] = item['ID']\\n    projected['ENTITY_ID'] = item['ENTITY_ID']\\n    projected['CALL'] = item['CALL']\\n    result[#result + 1] = projected\\n  end\\nend\\n_utils.array.markAsArray(result)\\nreturn result\\nlua}lua\"}"
            },
            "created_at": "2026-04-14T20:40:18.883182Z"
        },
        {
            "id": "9bb201a6-3705-42b9-8240-b4ce51767fa2",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_edit_context",
            "version": 2,
            "payload_json": {
                "allowed_change_areas": [
                    "lua body for key cleanedResult"
                ],
                "original_code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\nlua\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = _utils.array.new()\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    local projected = {}\\n    projected['ID'] = item['ID']\\n    projected['ENTITY_ID'] = item['ENTITY_ID']\\n    projected['CALL'] = item['CALL']\\n    result[#result + 1] = projected\\n  end\\nend\\n_utils.array.markAsArray(result)\\nreturn result\\nlua}lua\"}"
            },
            "created_at": "2026-04-14T20:40:43.789498Z"
        },
        {
            "id": "28050439-e2b2-45ef-8b01-b03c97eb9779",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_edit_context",
            "version": 3,
            "payload_json": {
                "allowed_change_areas": [
                    "lua body for key cleanedResult"
                ],
                "original_code": "{\"cleanedResult\":\"lua{local source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}"
            },
            "created_at": "2026-04-14T20:41:06.055113Z"
        },
        {
            "id": "ee0fd1dd-51af-42d7-a236-cc0155cfd2a0",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_edit_context",
            "version": 4,
            "payload_json": {
                "allowed_change_areas": [
                    "lua body for key cleanedResult"
                ],
                "original_code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}"
            },
            "created_at": "2026-04-14T20:41:28.962787Z"
        },
        {
            "id": "eb837623-0b77-47e1-a288-1e285c999b8f",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "code_edit_context",
            "version": 5,
            "payload_json": {
                "allowed_change_areas": [
                    "lua body for key cleanedResult"
                ],
                "original_code": "{\"cleanedResult\":\"lua{-- binding key: cleanedResult\\n-- binding key: cleanedResult\\nlocal source = wf.vars.RESTbody.result\\nif type(source) ~= 'table' then return nil end\\nlocal result = {}\\nfor i = 1, #source do\\n  local item = source[i]\\n  if type(item) == 'table' then\\n    table.insert(result, {ID = item.ID, ENTITY_ID = item.ENTITY_ID, CALL = item.CALL})\\n  end\\nend\\nreturn result}lua\"}"
            },
            "created_at": "2026-04-14T20:41:51.418374Z"
        },
        {
            "id": "918423fd-e7df-4e8b-8fab-22da92a57452",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "complexity_estimate",
            "version": 1,
            "payload_json": {
                "level": "medium",
                "max_code_repairs": 7,
                "max_contract_regenerations": 5,
                "max_test_regenerations": 5,
                "max_total_iterations": 20,
                "notes": "The contract is clear and straightforward, with no complex requirements or ambiguities. Есть глубокие пути доступа в runtime payload. Есть обязательные edge cases, которые должны пройти через тест-план.",
                "score": 50
            },
            "created_at": "2026-04-14T20:38:15.398311Z"
        },
        {
            "id": "b4b2eb56-b1fa-48fb-8fea-ab5122093dd5",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "contract",
            "version": 1,
            "payload_json": {
                "acceptance_criteria": [
                    "Ответ соответствует задаче пользователя",
                    "Код синтаксически исполним в целевой среде",
                    "Выход оформлен в нужном формате"
                ],
                "clarification_questions": [],
                "constraints": [
                    "task_type:field_projection",
                    "selection_fields:ID|ENTITY_ID|CALL",
                    "projection_mode:allowlist",
                    "use_direct_data_access",
                    "no_jsonpath",
                    "wrap_lua_in_jsonstring",
                    "prefer_minimal_solution",
                    "respect_lowcode_runtime",
                    "json_output_key:cleanedResult",
                    "lua_shape:statement_block",
                    "lua_helpers:table|string"
                ],
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "edge_cases": [
                    "Поле wf.vars.RESTbody.result отсутствует",
                    "Значение по пути wf.vars.RESTbody.result не соответствует типу array"
                ],
                "expected_behavior": [
                    "Считать restbodyResult из wf.vars.RESTbody.result",
                    "Вернуть результат в ключе cleanedResult, сохранив в каждом объекте только поля ID, ENTITY_ID, CALL"
                ],
                "goal": "Очистить структуру из wf.vars.RESTbody.result, сохранив только поля ID, ENTITY_ID, CALL, и вернуть cleanedResult",
                "incomplete_task": false,
                "inputs": [
                    {
                        "name": "restbodyResult",
                        "path": "wf.vars.RESTbody.result",
                        "required": true,
                        "sample_value": [
                            {
                                "CALL": "example_call_1",
                                "ENTITY_ID": 456,
                                "ID": 123,
                                "OTHER_KEY_1": "value1",
                                "OTHER_KEY_2": "value2"
                            },
                            {
                                "CALL": "example_call_2",
                                "ENTITY_ID": 101,
                                "EXTRA_KEY_1": "value3",
                                "EXTRA_KEY_2": "value4",
                                "ID": 789
                            }
                        ],
                        "source": "wf.vars.RESTbody",
                        "type": "array"
                    }
                ],
                "missing_information": [],
                "outputs": [
                    {
                        "format": "json_lua_binding",
                        "name": "cleanedResult",
                        "value_type": "array"
                    }
                ],
                "task_id": "b095c10e-b2ec-4e19-9462-03d17be44d16",
                "version": 1
            },
            "created_at": "2026-04-14T20:37:49.644906Z"
        },
        {
            "id": "3e4419dd-a066-4e44-a6d0-9b3738606545",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "contract_review_decision",
            "version": 1,
            "payload_json": {
                "artifact_type": "contract",
                "artifact_version": 1,
                "clarification_questions": [],
                "decision": "approve",
                "hallucinated_requirements": [],
                "missing_requirements": [],
                "needs_user_clarification": false,
                "reason_codes": [],
                "review_id": "6e53be6f-a58e-4dae-8e2f-d902f401d57a",
                "summary": "Контракт покрывает задачу и достаточен для кодогенерации и тест-плана",
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:38:15.392950Z"
        },
        {
            "id": "a1c7d19c-55a1-47a4-b4cb-47505b3c4202",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "generated_test_suite",
            "version": 1,
            "payload_json": {
                "entrypoint": "run_tests.lua",
                "files": [
                    {
                        "content": "local runtime = dofile(\"tests/helpers/runtime_mock.lua\")\nlocal candidate_loader = dofile(\"tests/helpers/candidate_loader.lua\")\nlocal cases = dofile(\"tests/cases.lua\")\nlocal interface_summary = dofile(\"tests/interface_summary.lua\")\n\nlocal candidate_path = arg[1] or \"candidate.json\"\nlocal candidate, load_err = candidate_loader.load_candidate(candidate_path)\nif not candidate then\n  io.stderr:write(\"FAILED to load candidate: \" .. tostring(load_err) .. \"\\n\")\n  os.exit(1)\nend\n\nlocal passed = 0\nlocal failed = 0\n\nfor _, case in ipairs(cases) do\n  local ok, err = runtime.run_case(case, candidate, interface_summary)\n  if ok then\n    passed = passed + 1\n    io.write(\"PASS \", case.case_id, \" \", case.title, \"\\n\")\n  else\n    failed = failed + 1\n    io.stderr:write(\"FAIL \" .. case.case_id .. \" \" .. case.title .. \": \" .. tostring(err) .. \"\\n\")\n  end\nend\n\nio.write(string.format(\"SUMMARY passed=%d failed=%d total=%d\\n\", passed, failed, #cases))\nif failed > 0 then\n  os.exit(1)\nend",
                        "kind": "helper",
                        "path": "run_tests.lua"
                    },
                    {
                        "content": "local M = {}\n\nfunction M.deep_copy(value)\n  if type(value) ~= \"table\" then\n    return value\n  end\n  local copy = {}\n  for key, nested_value in pairs(value) do\n    copy[M.deep_copy(key)] = M.deep_copy(nested_value)\n  end\n  return copy\nend\n\nfunction M.new_utils()\n  return {\n    array = {\n      new = function()\n        return {}\n      end,\n      markAsArray = function(arr)\n        if type(arr) == \"table\" then\n          rawset(arr, \"__octapi_array\", true)\n        end\n        return arr\n      end,\n    },\n  }\nend\n\nfunction M.normalize_nil_empty(value)\n  if M.is_nil_sentinel(value) then\n    return value\n  end\n  if value == \"\" then\n    return nil\n  end\n  if type(value) ~= \"table\" then\n    return value\n  end\n\n  local normalized = {}\n  for key, nested_value in pairs(value) do\n    if key ~= \"__octapi_array\" then\n      normalized[M.normalize_nil_empty(key)] = M.normalize_nil_empty(nested_value)\n    end\n  end\n  return normalized\nend\n\nfunction M.is_nil_sentinel(value)\n  return type(value) == \"table\" and value.__skebot_nil__ == true\nend\n\nfunction M.deep_equal(left, right)\n  left = M.normalize_nil_empty(left)\n  right = M.normalize_nil_empty(right)\n\n  if M.is_nil_sentinel(left) then\n    return right == nil or M.is_nil_sentinel(right)\n  end\n  if M.is_nil_sentinel(right) then\n    return left == nil or M.is_nil_sentinel(left)\n  end\n\n  if type(left) ~= type(right) then\n    return false\n  end\n  if type(left) ~= \"table\" then\n    return left == right\n  end\n\n  for key, left_value in pairs(left) do\n    if not M.deep_equal(left_value, right[key]) then\n      return false\n    end\n  end\n  for key, right_value in pairs(right) do\n    if not M.deep_equal(left[key], right_value) then\n      return false\n    end\n  end\n  return true\nend\n\nfunction M.build_wf(input_setup)\n  local wf = { vars = {}, initVariables = {} }\n  if type(input_setup) ~= \"table\" then\n    return wf\n  end\n\n  if type(input_setup.wf) == \"table\" then\n    local source = M.deep_copy(input_setup.wf)\n    wf.vars = type(source.vars) == \"table\" and source.vars or {}\n    wf.initVariables = type(source.initVariables) == \"table\" and source.initVariables or {}\n    for key, value in pairs(source) do\n      if key ~= \"vars\" and key ~= \"initVariables\" then\n        wf[key] = value\n      end\n    end\n    return wf\n  end\n\n  wf.vars = M.deep_copy(input_setup)\n  return wf\nend\n\nfunction M.unwrap_lua_block(block)\n  if type(block) ~= \"string\" then\n    return nil, \"code block must be a string\"\n  end\n  local inner = block:match(\"^lua%{(.*)%}lua$\")\n  if not inner then\n    return nil, \"code block must use lua{...}lua wrapper\"\n  end\n  return inner, nil\nend\n\nfunction M.matches_value_type(value, expected_type)\n  if expected_type == \"string\" then\n    return type(value) == \"string\"\n  end\n  if expected_type == \"number\" then\n    return type(value) == \"number\"\n  end\n  if expected_type == \"boolean\" then\n    return type(value) == \"boolean\"\n  end\n  if expected_type == \"object\" then\n    return type(value) == \"table\"\n  end\n  if string.sub(expected_type, 1, 6) == \"array<\" then\n    return type(value) == \"table\"\n  end\n  return value ~= nil\nend\n\nfunction M.base_env(wf, utils)\n  return {\n    _G = _G,\n    wf = wf,\n    _utils = utils,\n    ipairs = ipairs,\n    pairs = pairs,\n    next = next,\n    tonumber = tonumber,\n    tostring = tostring,\n    type = type,\n    math = math,\n    string = string,\n    table = table,\n    os = os,\n    utf8 = utf8,\n    assert = assert,\n    error = error,\n    pcall = pcall,\n    xpcall = xpcall,\n    select = select,\n    unpack = table.unpack,\n  }\nend\n\nfunction M.execute_candidate(candidate_map, interface_summary, input_setup)\n  local wf = M.build_wf(input_setup)\n  local utils = M.new_utils()\n  local env = M.base_env(wf, utils)\n  local observed = {}\n  local errors = {}\n\n  for _, output_key in ipairs(interface_summary.output_binding_keys) do\n    local block = candidate_map[output_key]\n    if type(block) ~= \"string\" then\n      errors[output_key] = \"missing code for output key \" .. output_key\n    else\n      local inner, unwrap_err = M.unwrap_lua_block(block)\n      if not inner then\n        errors[output_key] = unwrap_err\n      else\n        local chunk, load_err = load(inner, output_key, \"t\", env)\n        if not chunk then\n          errors[output_key] = load_err\n        else\n          local ok, result = pcall(chunk)\n          if ok then\n            observed[output_key] = result\n          else\n            errors[output_key] = result\n          end\n        end\n      end\n    end\n  end\n\n  return observed, errors\nend\n\nfunction M.primary_output_key(interface_summary, case)\n  if type(case.expected_observable) == \"table\" and type(case.expected_observable.output_key) == \"string\" then\n    return case.expected_observable.output_key\n  end\n  return interface_summary.output_binding_keys[1]\nend\n\nfunction M.value_for_case(observed, interface_summary, case)\n  local output_key = M.primary_output_key(interface_summary, case)\n  return observed[output_key], output_key\nend\n\nfunction M.assert_case(case, candidate_map, interface_summary, observed, errors)\n  local expected = case.expected_observable or {}\n  local output_key = M.primary_output_key(interface_summary, case)\n  local value = observed[output_key]\n\n  if case.oracle_type == \"exact_match\" then\n    if errors[output_key] then\n      return false, errors[output_key]\n    end\n    return M.deep_equal(value, expected.result), \"expected exact result mismatch\"\n  end\n\n  if case.oracle_type == \"type_shape_validation\" then\n    if expected.value_type then\n      if errors[output_key] then\n        return false, errors[output_key]\n      end\n      return M.matches_value_type(value, expected.value_type), \"value type mismatch\"\n    end\n    if expected.expected_input_type then\n      return errors[output_key] ~= nil or M.normalize_nil_empty(value) == nil, \"expected graceful invalid-input handling\"\n    end\n    return errors[output_key] == nil, errors[output_key]\n  end\n\n  if case.oracle_type == \"nil_empty_handling\" then\n    local normalized = M.normalize_nil_empty(value)\n    if type(expected.allowed) == \"table\" then\n      for _, allowed_value in ipairs(expected.allowed) do\n        if M.deep_equal(normalized, allowed_value) then\n          return true, nil\n        end\n      end\n      return false, \"nil/empty handling mismatch\"\n    end\n    if expected.missing_path then\n      -- Both \"nil return with no error\" and \"runtime error\" are valid responses to a missing path.\n      -- Lua code accessing a nil chain often raises \"attempt to index a nil value\"; that is fine.\n      local value_is_nil = (errors[output_key] == nil and normalized == nil)\n      local has_runtime_error = (errors[output_key] ~= nil)\n      return value_is_nil or has_runtime_error, \"missing-path handling mismatch\"\n    end\n    return errors[output_key] == nil, errors[output_key]\n  end\n\n  if case.oracle_type == \"format_validation\" then\n    local block = candidate_map[output_key]\n    if type(block) ~= \"string\" then\n      return false, \"missing output block for format validation\"\n    end\n    return block:match(\"^lua%{.*%}lua$\") ~= nil, \"output block must keep lua wrapper\"\n  end\n\n  if case.oracle_type == \"compatibility_validation\" then\n    return candidate_map[output_key] ~= nil, \"compatibility output key is missing\"\n  end\n\n  if case.oracle_type == \"idempotency_check\" then\n    local rerun_observed, rerun_errors = M.execute_candidate(candidate_map, interface_summary, case.input_setup)\n    if next(rerun_errors) ~= nil then\n      return false, \"candidate is not idempotent because second run errored\"\n    end\n    return M.deep_equal(observed, rerun_observed), \"same input produced different outputs\"\n  end\n\n  return false, \"unsupported oracle_type: \" .. tostring(case.oracle_type)\nend\n\nfunction M.run_case(case, candidate_map, interface_summary)\n  local observed, errors = M.execute_candidate(candidate_map, interface_summary, case.input_setup)\n  local ok, err = M.assert_case(case, candidate_map, interface_summary, observed, errors)\n  return ok, err\nend\n\nreturn M",
                        "kind": "helper",
                        "path": "tests/helpers/runtime_mock.lua"
                    },
                    {
                        "content": "local M = {}\n\nlocal function skip_ws(text, index)\n  while index <= #text do\n    local char = text:sub(index, index)\n    if char == \" \" or char == string.char(10) or char == string.char(13) or char == string.char(9) then\n      index = index + 1\n    else\n      break\n    end\n  end\n  return index\nend\n\nlocal function parse_string(text, index)\n  if text:sub(index, index) ~= '\"' then\n    error(\"expected string at index \" .. tostring(index))\n  end\n\n  index = index + 1\n  local parts = {}\n  while index <= #text do\n    local char = text:sub(index, index)\n    if char == '\"' then\n      return table.concat(parts), index + 1\n    end\n    if char == \"\\\\\" then\n      local escaped = text:sub(index + 1, index + 1)\n      local mapping = {\n        ['\"'] = '\"',\n        ['\\\\'] = '\\\\',\n        ['/'] = '/',\n        ['b'] = string.char(8),\n        ['f'] = string.char(12),\n        ['n'] = string.char(10),\n        ['r'] = string.char(13),\n        ['t'] = string.char(9),\n      }\n      if escaped == \"u\" then\n        local hex = text:sub(index + 2, index + 5)\n        local codepoint = tonumber(hex, 16)\n        if not codepoint then\n          error(\"invalid unicode escape at index \" .. tostring(index))\n        end\n        table.insert(parts, utf8.char(codepoint))\n        index = index + 6\n      else\n        local mapped = mapping[escaped]\n        if not mapped then\n          error(\"invalid escape at index \" .. tostring(index))\n        end\n        table.insert(parts, mapped)\n        index = index + 2\n      end\n    else\n      table.insert(parts, char)\n      index = index + 1\n    end\n  end\n  error(\"unterminated string literal\")\nend\n\nlocal function parse_object(text, index)\n  local result = {}\n  index = skip_ws(text, index)\n  if text:sub(index, index) ~= \"{\" then\n    error(\"expected object at index \" .. tostring(index))\n  end\n  index = skip_ws(text, index + 1)\n  if text:sub(index, index) == \"}\" then\n    return result, index + 1\n  end\n\n  while index <= #text do\n    local key\n    key, index = parse_string(text, index)\n    index = skip_ws(text, index)\n    if text:sub(index, index) ~= \":\" then\n      error(\"expected ':' after object key\")\n    end\n    index = skip_ws(text, index + 1)\n    local value\n    value, index = parse_string(text, index)\n    result[key] = value\n    index = skip_ws(text, index)\n    local separator = text:sub(index, index)\n    if separator == \"}\" then\n      return result, index + 1\n    end\n    if separator ~= \",\" then\n      error(\"expected ',' between object fields\")\n    end\n    index = skip_ws(text, index + 1)\n  end\n\n  error(\"unterminated JSON object\")\nend\n\nfunction M.load_candidate(path)\n  local file, open_err = io.open(path, \"r\")\n  if not file then\n    return nil, open_err\n  end\n  local content = file:read(\"*a\")\n  file:close()\n\n  local ok, parsed_or_err = pcall(function()\n    local parsed, index = parse_object(content, 1)\n    index = skip_ws(content, index)\n    if index <= #content then\n      error(\"unexpected trailing content\")\n    end\n    return parsed\n  end)\n\n  if ok then\n    return parsed_or_err, nil\n  end\n  return nil, parsed_or_err\nend\n\nreturn M",
                        "kind": "helper",
                        "path": "tests/helpers/candidate_loader.lua"
                    },
                    {
                        "content": "return { { [\"case_id\"] = \"TP-001\", [\"title\"] = \"Базовый happy path\", [\"kind\"] = \"happy\", [\"purpose\"] = \"Проверить, что очистить структуру из wf.vars.restbody.result, сохранив только поля id, entity_id, call, и вернуть cleanedresult\", [\"input_setup\"] = { [\"wf\"] = { [\"vars\"] = { [\"RESTbody\"] = { [\"result\"] = { { [\"CALL\"] = \"example_call_1\", [\"ENTITY_ID\"] = 456, [\"ID\"] = 123, [\"OTHER_KEY_1\"] = \"value1\", [\"OTHER_KEY_2\"] = \"value2\" }, { [\"CALL\"] = \"example_call_2\", [\"ENTITY_ID\"] = 101, [\"EXTRA_KEY_1\"] = \"value3\", [\"EXTRA_KEY_2\"] = \"value4\", [\"ID\"] = 789 } } } } } }, [\"expected_observable\"] = { [\"result\"] = { { [\"CALL\"] = \"example_call_1\", [\"ENTITY_ID\"] = 456, [\"ID\"] = 123 }, { [\"CALL\"] = \"example_call_2\", [\"ENTITY_ID\"] = 101, [\"ID\"] = 789 } } }, [\"oracle_type\"] = \"exact_match\", [\"priority\"] = \"high\" }, { [\"case_id\"] = \"TP-002\", [\"title\"] = \"Поле wf.vars.RESTbody.result отсутствует\", [\"kind\"] = \"edge\", [\"purpose\"] = \"Проверить edge case: Поле wf.vars.RESTbody.result отсутствует\", [\"input_setup\"] = { [\"wf\"] = { [\"vars\"] = { [\"RESTbody\"] = {  } } } }, [\"expected_observable\"] = { [\"handling\"] = \"graceful_missing_input\", [\"missing_path\"] = \"wf.vars.RESTbody.result\", [\"output_key\"] = \"cleanedResult\" }, [\"oracle_type\"] = \"nil_empty_handling\", [\"priority\"] = \"high\" }, { [\"case_id\"] = \"TP-003\", [\"title\"] = \"Значение по пути wf.vars.RESTbody.result не соответствует типу array\", [\"kind\"] = \"negative\", [\"purpose\"] = \"Проверить edge case: Значение по пути wf.vars.RESTbody.result не соответствует типу array\", [\"input_setup\"] = { [\"wf\"] = { [\"vars\"] = { [\"RESTbody\"] = { [\"result\"] = { [\"__skebot_nil__\"] = true } } } } }, [\"expected_observable\"] = { [\"expected_input_type\"] = \"array\", [\"input_path\"] = \"wf.vars.RESTbody.result\", [\"output_key\"] = \"cleanedResult\" }, [\"oracle_type\"] = \"type_shape_validation\", [\"priority\"] = \"medium\" }, { [\"case_id\"] = \"TP-004\", [\"title\"] = \"Формат выхода соответствует контракту\", [\"kind\"] = \"edge\", [\"purpose\"] = \"Проверить форматирование результата и output binding\", [\"input_setup\"] = { [\"wf\"] = { [\"vars\"] = { [\"RESTbody\"] = { [\"result\"] = { { [\"CALL\"] = \"example_call_1\", [\"ENTITY_ID\"] = 456, [\"ID\"] = 123, [\"OTHER_KEY_1\"] = \"value1\", [\"OTHER_KEY_2\"] = \"value2\" }, { [\"CALL\"] = \"example_call_2\", [\"ENTITY_ID\"] = 101, [\"EXTRA_KEY_1\"] = \"value3\", [\"EXTRA_KEY_2\"] = \"value4\", [\"ID\"] = 789 } } } } } }, [\"expected_observable\"] = { [\"format\"] = \"json_lua_binding\", [\"output_key\"] = \"cleanedResult\", [\"task_type\"] = \"field_projection\" }, [\"oracle_type\"] = \"format_validation\", [\"priority\"] = \"high\" }, { [\"case_id\"] = \"TP-005\", [\"title\"] = \"Повторный запуск дает тот же observable result\", [\"kind\"] = \"edge\", [\"purpose\"] = \"Проверить идемпотентность на одинаковом входе для pure-преобразования\", [\"input_setup\"] = { [\"wf\"] = { [\"vars\"] = { [\"RESTbody\"] = { [\"result\"] = { { [\"CALL\"] = \"example_call_1\", [\"ENTITY_ID\"] = 456, [\"ID\"] = 123, [\"OTHER_KEY_1\"] = \"value1\", [\"OTHER_KEY_2\"] = \"value2\" }, { [\"CALL\"] = \"example_call_2\", [\"ENTITY_ID\"] = 101, [\"EXTRA_KEY_1\"] = \"value3\", [\"EXTRA_KEY_2\"] = \"value4\", [\"ID\"] = 789 } } } } } }, [\"expected_observable\"] = { [\"output_key\"] = \"cleanedResult\", [\"same_input_same_output\"] = true }, [\"oracle_type\"] = \"idempotency_check\", [\"priority\"] = \"medium\" } }",
                        "kind": "fixture",
                        "path": "tests/cases.lua"
                    },
                    {
                        "content": "return { [\"output_binding_keys\"] = { \"cleanedResult\" } }",
                        "kind": "fixture",
                        "path": "tests/interface_summary.lua"
                    }
                ],
                "runtime": "lua_lowcode_harness",
                "test_plan_id": "2250354d-c6f6-4a74-89f2-b0fa7ff71ff7",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "version": 1
            },
            "created_at": "2026-04-14T20:39:44.561587Z"
        },
        {
            "id": "1938a2e2-9faf-49c6-91d9-f08a593ec250",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "regeneration_brief",
            "version": 1,
            "payload_json": {
                "artifact_fingerprint": "02238f6cfd2e5beb5880c12d4dff8f19e21528010c34a8bd3cb1c2eae23b904f",
                "clarification_questions": [],
                "do_not_repeat": [
                    "Не повторять oracle кейса TP-003 без исправления expected_observable."
                ],
                "hallucinated_requirements": [],
                "missing_requirements": [
                    "Скорректировать oracle-ожидания для failing test cases — они должны соответствовать реальному поведению кода, а не гипотетическим требованиям."
                ],
                "reason_codes": [
                    "repair_escalation_to_test_plan"
                ],
                "regeneration_brief_id": "4dd03f8a-d5c7-4f0a-97aa-1ae3be8ef06f",
                "required_changes": [
                    "Скорректировать oracle-ожидания для failing test cases — они должны соответствовать реальному поведению кода, а не гипотетическим требованиям."
                ],
                "review_fingerprint": "73d5f5a3bc1fbd9ed6e796dd15114b7b20a8aac81161608ddab106e44274a1e2",
                "source_stage": "repair_analysis",
                "strategy_level": 1,
                "target_artifact_type": "test_plan",
                "target_artifact_version": 1,
                "trigger_review_id": "627419b0-bc98-4cfe-826e-7e6cb6d6ed54",
                "version": 1,
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:41:51.517623Z"
        },
        {
            "id": "74dd135d-6d0f-4204-b01e-9f486f3221d4",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 1,
            "payload_json": {
                "affected_case_ids": [
                    "TP-001",
                    "TP-005"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "6db33061d27b428f9d6a53f3b77b161da7c98c797bfaf0807a224cdea4bd5010",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "e2a704ac-b431-4572-af7d-55d049592365",
                "confidence": 0.82,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "7db42656-8b69-458b-842c-15d88f20fcef",
                "failure_fingerprint": "f77e2bf584e029ec3bb14d66a2ba43fa397f7b6e08c89d13559a25a0b492fa65",
                "failure_kinds": [
                    "runtime_error",
                    "assertion_failure"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL.",
                    "Исправить Lua syntax error в одном или нескольких binding blocks.",
                    "Исправить логику вычисления результата — тест обнаружил несоответствие: TP-005: ожидалось '', получено 'candidate is not idempotent because second run errored'"
                ],
                "observed_failures": [
                    "TP-001: [string \"cleanedResult\"]:2: syntax error near 'local' | stderr: [string \"cleanedResult\"]:2: syntax error near 'local'",
                    "TP-005 [assertion_failure]: actual='candidate is not idempotent because second run errored'"
                ],
                "repair_brief_id": "82d8bb74-9c92-45e8-90af-97b27354b6d0",
                "strategy_level": 1,
                "suggested_strategy": "llm_repair_from_brief",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "code",
                "version": 1
            },
            "created_at": "2026-04-14T20:39:44.734445Z"
        },
        {
            "id": "eee39a6d-dc9b-4c5a-8dd4-3e942aac08c6",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 2,
            "payload_json": {
                "affected_case_ids": [
                    "TP-001",
                    "TP-005"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "8b9e3d00b555703a7dec971af9c1bb30ff89b40c80825ee9036ec21c385efc03",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "80f94f77-f908-4650-b283-6348d38b68d7",
                "confidence": 0.82,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "fbf10dfe-eff2-4dab-a0c8-898094ff8c3e",
                "failure_fingerprint": "f77e2bf584e029ec3bb14d66a2ba43fa397f7b6e08c89d13559a25a0b492fa65",
                "failure_kinds": [
                    "runtime_error",
                    "assertion_failure"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL.",
                    "Исправить Lua syntax error в одном или нескольких binding blocks.",
                    "Исправить логику вычисления результата — тест обнаружил несоответствие: TP-005: ожидалось '', получено 'candidate is not idempotent because second run errored'"
                ],
                "observed_failures": [
                    "TP-001: [string \"cleanedResult\"]:3: syntax error near 'local' | stderr: [string \"cleanedResult\"]:3: syntax error near 'local'",
                    "TP-005 [assertion_failure]: actual='candidate is not idempotent because second run errored'"
                ],
                "repair_brief_id": "1e3b68b9-7a46-49b4-9d52-8d26a4bc74b4",
                "strategy_level": 2,
                "suggested_strategy": "llm_repair_from_brief_with_prior_failures",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "code",
                "version": 2
            },
            "created_at": "2026-04-14T20:40:18.969637Z"
        },
        {
            "id": "f3c6d9de-7ac5-4395-bfc4-b439cbd0b258",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 3,
            "payload_json": {
                "affected_case_ids": [
                    "TP-003"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "b45d24aa8f5e43441081170cd77b6eee32380a9ba4f6c7ecd6b4d1323e1c39cb",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "b9f55545-aeeb-4ae9-a04c-21cbbf97db6f",
                "confidence": 0.82,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "c6bbfbd3-0f1b-4fcf-8e6c-0db88e551569",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_kinds": [
                    "runtime_error"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL."
                ],
                "observed_failures": [
                    "TP-003: expected graceful invalid-input handling | stderr: expected graceful invalid-input handling"
                ],
                "repair_brief_id": "f558530c-be96-41ec-91fc-0b63d3d58341",
                "strategy_level": 1,
                "suggested_strategy": "llm_repair_from_brief_with_prior_failures",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "code",
                "version": 3
            },
            "created_at": "2026-04-14T20:40:43.880214Z"
        },
        {
            "id": "ff0cc98e-212d-4304-9619-9d866d54246b",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 4,
            "payload_json": {
                "affected_case_ids": [
                    "TP-003"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "8b649808cbe3b3aa3266455a0b8ccd7cfb33746890b430b0f8c8ea7c7e660ef0",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "27781708-cdac-4c9d-80d8-6b6f76c3f1d1",
                "confidence": 0.82,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "6e5b3e3c-1d61-456a-987e-a21a2c3698ad",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_kinds": [
                    "runtime_error"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL."
                ],
                "observed_failures": [
                    "TP-003: expected graceful invalid-input handling | stderr: expected graceful invalid-input handling"
                ],
                "repair_brief_id": "d44f349c-f31d-48a0-8719-b8344bbb0a55",
                "strategy_level": 2,
                "suggested_strategy": "llm_repair_from_brief_with_prior_failures",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "code",
                "version": 4
            },
            "created_at": "2026-04-14T20:41:06.142815Z"
        },
        {
            "id": "cf102cd2-0b1a-4bea-9fc0-d9d018da75fa",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 5,
            "payload_json": {
                "affected_case_ids": [
                    "TP-003"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "bc215811105b6f8184c60037c2fff68d873e417e9a546fb2009bd84dd9e1cc16",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "6546e9a7-e520-4e5a-9f97-0f496a033f7e",
                "confidence": 0.82,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "0021ac51-0267-44eb-bb8b-53be93f8a5c4",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_kinds": [
                    "runtime_error"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL."
                ],
                "observed_failures": [
                    "TP-003: expected graceful invalid-input handling | stderr: expected graceful invalid-input handling"
                ],
                "repair_brief_id": "054e6cc2-b750-45ec-8eca-1b4651cd9572",
                "strategy_level": 3,
                "suggested_strategy": "llm_repair_from_brief_with_prior_failures",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "code",
                "version": 5
            },
            "created_at": "2026-04-14T20:41:29.053522Z"
        },
        {
            "id": "c80cf860-3dd5-4dd1-bb74-e57be3af3727",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "repair_brief",
            "version": 6,
            "payload_json": {
                "affected_case_ids": [
                    "TP-003"
                ],
                "affected_output_keys": [
                    "cleanedResult"
                ],
                "artifact_fingerprint": "8b649808cbe3b3aa3266455a0b8ccd7cfb33746890b430b0f8c8ea7c7e660ef0",
                "can_be_solved_without_user": true,
                "clarification_questions": [],
                "code_candidate_id": "19e2f9c5-214d-44e7-8170-09452293a3e9",
                "confidence": 0.68,
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "do_not_change": [
                    "Не менять выходной ключ cleanedResult",
                    "Не менять формат json_lua_binding"
                ],
                "execution_id": "112daa5c-33a9-4333-bb17-00809268ab6f",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_kinds": [
                    "runtime_error"
                ],
                "fix_targets": [
                    "Сохранить в результате только поля ID, ENTITY_ID, CALL."
                ],
                "observed_failures": [
                    "TP-003: expected graceful invalid-input handling | stderr: expected graceful invalid-input handling"
                ],
                "repair_brief_id": "627419b0-bc98-4cfe-826e-7e6cb6d6ed54",
                "strategy_level": 1,
                "suggested_strategy": "regenerate_test_plan",
                "suspected_input_paths": [
                    "wf.vars.RESTbody.result"
                ],
                "suspected_root_cause": "test_plan",
                "version": 6
            },
            "created_at": "2026-04-14T20:41:51.505701Z"
        },
        {
            "id": "2644d570-5204-4b95-b603-26e39e564130",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "task_envelope",
            "version": 1,
            "payload_json": {
                "context": {
                    "clarification_history": [],
                    "existing_code": null,
                    "files": [],
                    "runtime_payload": {
                        "wf": {
                            "vars": {
                                "RESTbody": {
                                    "result": [
                                        {
                                            "CALL": "example_call_1",
                                            "ENTITY_ID": 456,
                                            "ID": 123,
                                            "OTHER_KEY_1": "value1",
                                            "OTHER_KEY_2": "value2"
                                        },
                                        {
                                            "CALL": "example_call_2",
                                            "ENTITY_ID": 101,
                                            "EXTRA_KEY_1": "value3",
                                            "EXTRA_KEY_2": "value4",
                                            "ID": 789
                                        }
                                    ]
                                }
                            }
                        }
                    }
                },
                "created_at": "2026-04-14T20:37:23.662278Z",
                "language": "ru",
                "mode": "lowcode_binding",
                "session_id": "f0e6a5d3-744e-4c13-9689-ceb19699ba4c",
                "task_id": "b095c10e-b2ec-4e19-9462-03d17be44d16",
                "ui_settings": {
                    "auto_execute_tests": true,
                    "auto_repair": true,
                    "enable_retrieval": true,
                    "fast_mode": false,
                    "generate_md_explanation": false,
                    "show_contract": true,
                    "show_stage_summaries": true,
                    "show_test_plan": true
                },
                "user_prompt": "Для полученных данных из предыдущего REST запроса очисти значения переменных ID, ENTITY_ID, CALL"
            },
            "created_at": "2026-04-14T20:37:23.674579Z"
        },
        {
            "id": "56636980-d24a-4c0e-93ce-18c46e966f2d",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "test_plan",
            "version": 1,
            "payload_json": {
                "cases": [
                    {
                        "case_id": "TP-001",
                        "expected_observable": {
                            "result": [
                                {
                                    "CALL": "example_call_1",
                                    "ENTITY_ID": 456,
                                    "ID": 123
                                },
                                {
                                    "CALL": "example_call_2",
                                    "ENTITY_ID": 101,
                                    "ID": 789
                                }
                            ]
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "RESTbody": {
                                        "result": [
                                            {
                                                "CALL": "example_call_1",
                                                "ENTITY_ID": 456,
                                                "ID": 123,
                                                "OTHER_KEY_1": "value1",
                                                "OTHER_KEY_2": "value2"
                                            },
                                            {
                                                "CALL": "example_call_2",
                                                "ENTITY_ID": 101,
                                                "EXTRA_KEY_1": "value3",
                                                "EXTRA_KEY_2": "value4",
                                                "ID": 789
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                        "kind": "happy",
                        "oracle_type": "exact_match",
                        "priority": "high",
                        "purpose": "Проверить, что очистить структуру из wf.vars.restbody.result, сохранив только поля id, entity_id, call, и вернуть cleanedresult",
                        "title": "Базовый happy path"
                    },
                    {
                        "case_id": "TP-002",
                        "expected_observable": {
                            "handling": "graceful_missing_input",
                            "missing_path": "wf.vars.RESTbody.result",
                            "output_key": "cleanedResult"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "RESTbody": {}
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "nil_empty_handling",
                        "priority": "high",
                        "purpose": "Проверить edge case: Поле wf.vars.RESTbody.result отсутствует",
                        "title": "Поле wf.vars.RESTbody.result отсутствует"
                    },
                    {
                        "case_id": "TP-003",
                        "expected_observable": {
                            "expected_input_type": "array",
                            "input_path": "wf.vars.RESTbody.result",
                            "output_key": "cleanedResult"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "RESTbody": {
                                        "result": null
                                    }
                                }
                            }
                        },
                        "kind": "negative",
                        "oracle_type": "type_shape_validation",
                        "priority": "medium",
                        "purpose": "Проверить edge case: Значение по пути wf.vars.RESTbody.result не соответствует типу array",
                        "title": "Значение по пути wf.vars.RESTbody.result не соответствует типу array"
                    },
                    {
                        "case_id": "TP-004",
                        "expected_observable": {
                            "format": "json_lua_binding",
                            "output_key": "cleanedResult",
                            "task_type": "field_projection"
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "RESTbody": {
                                        "result": [
                                            {
                                                "CALL": "example_call_1",
                                                "ENTITY_ID": 456,
                                                "ID": 123,
                                                "OTHER_KEY_1": "value1",
                                                "OTHER_KEY_2": "value2"
                                            },
                                            {
                                                "CALL": "example_call_2",
                                                "ENTITY_ID": 101,
                                                "EXTRA_KEY_1": "value3",
                                                "EXTRA_KEY_2": "value4",
                                                "ID": 789
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "format_validation",
                        "priority": "high",
                        "purpose": "Проверить форматирование результата и output binding",
                        "title": "Формат выхода соответствует контракту"
                    },
                    {
                        "case_id": "TP-005",
                        "expected_observable": {
                            "output_key": "cleanedResult",
                            "same_input_same_output": true
                        },
                        "input_setup": {
                            "wf": {
                                "vars": {
                                    "RESTbody": {
                                        "result": [
                                            {
                                                "CALL": "example_call_1",
                                                "ENTITY_ID": 456,
                                                "ID": 123,
                                                "OTHER_KEY_1": "value1",
                                                "OTHER_KEY_2": "value2"
                                            },
                                            {
                                                "CALL": "example_call_2",
                                                "ENTITY_ID": 101,
                                                "EXTRA_KEY_1": "value3",
                                                "EXTRA_KEY_2": "value4",
                                                "ID": 789
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                        "kind": "edge",
                        "oracle_type": "idempotency_check",
                        "priority": "medium",
                        "purpose": "Проверить идемпотентность на одинаковом входе для pure-преобразования",
                        "title": "Повторный запуск дает тот же observable result"
                    }
                ],
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "coverage_summary": {
                    "edge_cases": true,
                    "happy_path": true,
                    "negative_cases": true
                },
                "test_plan_id": "2250354d-c6f6-4a74-89f2-b0fa7ff71ff7",
                "version": 1
            },
            "created_at": "2026-04-14T20:38:47.146539Z"
        },
        {
            "id": "4f4872f4-4797-47ec-90c1-ca6922d4b8af",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "artifact_type": "test_plan_review_decision",
            "version": 1,
            "payload_json": {
                "artifact_type": "test_plan",
                "artifact_version": 1,
                "clarification_questions": [],
                "decision": "approve",
                "hallucinated_requirements": [],
                "missing_requirements": [],
                "needs_user_clarification": false,
                "reason_codes": [],
                "review_id": "f9a7ace6-1e70-4264-8f1d-f6ec812b4fd9",
                "summary": "План тестов покрывает контракт и достаточен для генерации исполнимых тестов",
                "weakened_requirements": []
            },
            "created_at": "2026-04-14T20:39:20.684277Z"
        }
    ],
    "events": [
        {
            "id": "52eb5872-d39f-4565-bb2b-54eb5ae24128",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "task_intake",
            "status": "completed",
            "summary": "Создан новый job для пользовательской задачи",
            "payload_json": {
                "session_id": "f0e6a5d3-744e-4c13-9689-ceb19699ba4c",
                "task_id": "b095c10e-b2ec-4e19-9462-03d17be44d16"
            },
            "created_at": "2026-04-14T20:37:23.662278Z"
        },
        {
            "id": "2c63f2b4-f494-4c5c-bb39-4abea48bcf7a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_build",
            "status": "pending",
            "summary": "Job поставлен в очередь на построение контракта",
            "payload_json": null,
            "created_at": "2026-04-14T20:37:23.693233Z"
        },
        {
            "id": "e16e1045-fd9f-4a17-8e70-dadf76b7d9e6",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_build",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Builder",
            "payload_json": {},
            "created_at": "2026-04-14T20:37:23.708213Z"
        },
        {
            "id": "2b3e308f-e61e-43c1-973f-e48276bc3292",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_build",
            "status": "completed",
            "summary": "Contract Builder сформировал формальный контракт",
            "payload_json": {
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "version": 1
            },
            "created_at": "2026-04-14T20:37:49.670782Z"
        },
        {
            "id": "2731298c-ff82-4767-8ef5-2c073439a954",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_review",
            "status": "pending",
            "summary": "Контракт собран, переход к Contract Reviewer",
            "payload_json": {
                "contract_id": "a4601c16-0264-4290-bcca-d1aea1302442",
                "contract_version": 1
            },
            "created_at": "2026-04-14T20:37:49.679772Z"
        },
        {
            "id": "8e048ff9-aee3-4865-a92a-686143f0d55b",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Contract Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:37:49.689417Z"
        },
        {
            "id": "55374a29-16de-4e68-ae9b-c72eb384b55f",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "contract_review",
            "status": "completed",
            "summary": "Контракт покрывает задачу и достаточен для кодогенерации и тест-плана",
            "payload_json": {
                "clarification_id": null,
                "complexity_level": "medium",
                "decision": "approve",
                "review_id": "6e53be6f-a58e-4dae-8e2f-d902f401d57a"
            },
            "created_at": "2026-04-14T20:38:15.402380Z"
        },
        {
            "id": "8e459ca9-38ad-45f6-9b23-03c04a5b0d58",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_plan_generation",
            "status": "pending",
            "summary": "Контракт утвержден, переход к Test Planner",
            "payload_json": {
                "contract_version": 1,
                "review_id": "6e53be6f-a58e-4dae-8e2f-d902f401d57a"
            },
            "created_at": "2026-04-14T20:38:15.413760Z"
        },
        {
            "id": "e4ff338a-169d-415a-b9b6-a228ccc44fc1",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_plan_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Planner",
            "payload_json": {},
            "created_at": "2026-04-14T20:38:15.423102Z"
        },
        {
            "id": "459682d9-ea49-45bb-853c-2d48590847c6",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_plan_generation",
            "status": "completed",
            "summary": "Test Planner сформировал план тестов по контракту",
            "payload_json": {
                "test_plan_id": "2250354d-c6f6-4a74-89f2-b0fa7ff71ff7",
                "version": 1
            },
            "created_at": "2026-04-14T20:38:47.151746Z"
        },
        {
            "id": "e8cf367d-331f-4703-b6a2-b314fcaaa5b7",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_review",
            "status": "pending",
            "summary": "План тестов собран, переход к Test Plan Reviewer",
            "payload_json": {
                "test_plan_id": "2250354d-c6f6-4a74-89f2-b0fa7ff71ff7",
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:38:47.160145Z"
        },
        {
            "id": "2831a8d5-2683-493a-a02f-a1f892d1a49a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_review",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Plan Reviewer",
            "payload_json": {},
            "created_at": "2026-04-14T20:38:47.170691Z"
        },
        {
            "id": "c09abb27-c42c-44c6-afaa-8ce51c2fd1b2",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_review",
            "status": "completed",
            "summary": "План тестов покрывает контракт и достаточен для генерации исполнимых тестов",
            "payload_json": {
                "clarification_id": null,
                "decision": "approve",
                "review_id": "f9a7ace6-1e70-4264-8f1d-f6ec812b4fd9",
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:39:20.689837Z"
        },
        {
            "id": "51a72db9-15e4-47bb-a734-6c7e30a43937",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "code_generation",
            "status": "pending",
            "summary": "План тестов утвержден, переход к Coder",
            "payload_json": {
                "review_id": "f9a7ace6-1e70-4264-8f1d-f6ec812b4fd9",
                "test_plan_version": 1
            },
            "created_at": "2026-04-14T20:39:20.701970Z"
        },
        {
            "id": "7aa129f4-97d2-495a-b35f-7725691f4d52",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "code_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по контракту",
            "payload_json": {},
            "created_at": "2026-04-14T20:39:20.712440Z"
        },
        {
            "id": "a190758a-707e-4f9e-a31e-959ca2e37c03",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "code_generation",
            "status": "completed",
            "summary": "Coder сгенерировал CodeCandidate по контракту",
            "payload_json": {
                "code_candidate_id": "e2a704ac-b431-4572-af7d-55d049592365",
                "version": 1
            },
            "created_at": "2026-04-14T20:39:44.536606Z"
        },
        {
            "id": "1f56e0ae-f366-4090-b600-45848ad27e78",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_generation",
            "status": "pending",
            "summary": "Код сгенерирован, переход к Tester",
            "payload_json": {
                "code_candidate_id": "e2a704ac-b431-4572-af7d-55d049592365",
                "code_candidate_version": 1
            },
            "created_at": "2026-04-14T20:39:44.544775Z"
        },
        {
            "id": "b3ea8a7e-64de-4d4a-a120-3ded89efe674",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Tester",
            "payload_json": {},
            "created_at": "2026-04-14T20:39:44.554151Z"
        },
        {
            "id": "6849de8a-e9b9-4232-91ed-714c08f1c23a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_generation",
            "status": "completed",
            "summary": "Tester сгенерировал исполнимый Lua test harness",
            "payload_json": {
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "version": 1
            },
            "created_at": "2026-04-14T20:39:44.566734Z"
        },
        {
            "id": "c6008c33-f88e-4ee2-813b-80826c69e4a5",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Test suite готов, переход к Executor",
            "payload_json": {
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "test_suite_version": 1
            },
            "created_at": "2026-04-14T20:39:44.574957Z"
        },
        {
            "id": "9d43f49e-e362-43ed-93e3-900d689f77e6",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:39:44.584045Z"
        },
        {
            "id": "ad953870-885f-4198-bb33-06b56d2f6a85",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "7db42656-8b69-458b-842c-15d88f20fcef",
                "failure_signature": "[string \"cleanedResult\"]:2: syntax error near 'local'",
                "source": "executor",
                "status": "failed",
                "tests_failed": 2,
                "tests_passed": 3
            },
            "created_at": "2026-04-14T20:39:44.657463Z"
        },
        {
            "id": "0cbe7cc2-f6aa-4cde-83af-2e6e5c95416e",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "7db42656-8b69-458b-842c-15d88f20fcef"
            },
            "created_at": "2026-04-14T20:39:44.711310Z"
        },
        {
            "id": "47223441-a67b-4a75-9fa2-5d54aa31da03",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:39:44.720910Z"
        },
        {
            "id": "d08d8c95-ab84-4060-bc9f-fbd71828b616",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "6db33061d27b428f9d6a53f3b77b161da7c98c797bfaf0807a224cdea4bd5010",
                "failure_fingerprint": "f77e2bf584e029ec3bb14d66a2ba43fa397f7b6e08c89d13559a25a0b492fa65",
                "failure_signature": "[string \"cleanedResult\"]:2: syntax error near 'local'",
                "repair_brief_id": "82d8bb74-9c92-45e8-90af-97b27354b6d0",
                "repair_brief_version": 1,
                "root_cause": "code",
                "source": "runtime_diagnostics",
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:39:44.738544Z"
        },
        {
            "id": "b1b627db-4c4b-42e9-9c14-4cf648b9441f",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как code, переход к repair coding",
            "payload_json": {
                "loop_kind": "code_repair",
                "repair_brief_version": 1,
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:39:44.752134Z"
        },
        {
            "id": "c51ef039-ff89-4d23-9b68-3a879a20a0c4",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по RepairBrief",
            "payload_json": {},
            "created_at": "2026-04-14T20:39:44.761739Z"
        },
        {
            "id": "196be07a-9662-4331-b1a0-892a4a1cc37c",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "completed",
            "summary": "Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            "payload_json": {
                "code_candidate_id": "80f94f77-f908-4650-b283-6348d38b68d7",
                "version": 2
            },
            "created_at": "2026-04-14T20:40:18.893395Z"
        },
        {
            "id": "a6518420-a1b0-404c-9220-2d3ef6be29a9",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Исправленный код готов, переход к повторному исполнению",
            "payload_json": {
                "code_candidate_version": 2
            },
            "created_at": "2026-04-14T20:40:18.902348Z"
        },
        {
            "id": "2b9bc504-43ad-45d5-8488-a8f7861a25e0",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:18.912354Z"
        },
        {
            "id": "913cfdd9-e98e-42ff-a28b-36c3534a7288",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "fbf10dfe-eff2-4dab-a0c8-898094ff8c3e",
                "failure_signature": "[string \"cleanedResult\"]:3: syntax error near 'local'",
                "source": "executor",
                "status": "failed",
                "tests_failed": 2,
                "tests_passed": 3
            },
            "created_at": "2026-04-14T20:40:18.932401Z"
        },
        {
            "id": "07b8364d-ffcf-4000-a53f-d4700e65219a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "fbf10dfe-eff2-4dab-a0c8-898094ff8c3e"
            },
            "created_at": "2026-04-14T20:40:18.946352Z"
        },
        {
            "id": "edc9ecdc-222f-463e-858b-4d6f7646f195",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:18.956221Z"
        },
        {
            "id": "33606a76-9d0d-4c77-8c62-050afbf0b860",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "8b9e3d00b555703a7dec971af9c1bb30ff89b40c80825ee9036ec21c385efc03",
                "failure_fingerprint": "f77e2bf584e029ec3bb14d66a2ba43fa397f7b6e08c89d13559a25a0b492fa65",
                "failure_signature": "[string \"cleanedResult\"]:3: syntax error near 'local'",
                "repair_brief_id": "1e3b68b9-7a46-49b4-9d52-8d26a4bc74b4",
                "repair_brief_version": 2,
                "root_cause": "code",
                "source": "runtime_diagnostics",
                "strategy_level": 2
            },
            "created_at": "2026-04-14T20:40:18.974195Z"
        },
        {
            "id": "67984bef-0a69-4bbd-8bfe-030b88b66b5d",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как code, переход к repair coding",
            "payload_json": {
                "loop_kind": "code_repair",
                "repair_brief_version": 2,
                "strategy_level": 2
            },
            "created_at": "2026-04-14T20:40:19.007200Z"
        },
        {
            "id": "9281ef06-a122-46d4-8f93-14fda7261487",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по RepairBrief",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:19.017608Z"
        },
        {
            "id": "b029e73c-f1b7-47bb-8cae-bb2aff39dc45",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "completed",
            "summary": "Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            "payload_json": {
                "code_candidate_id": "b9f55545-aeeb-4ae9-a04c-21cbbf97db6f",
                "version": 3
            },
            "created_at": "2026-04-14T20:40:43.799637Z"
        },
        {
            "id": "2177f983-494e-402a-b99c-4397e9b2204a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Исправленный код готов, переход к повторному исполнению",
            "payload_json": {
                "code_candidate_version": 3
            },
            "created_at": "2026-04-14T20:40:43.809374Z"
        },
        {
            "id": "6f490a66-9644-4fd3-a04f-02ba0cf59297",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:43.819349Z"
        },
        {
            "id": "5e5291b4-af4c-4328-a583-57ce09f91b27",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "c6bbfbd3-0f1b-4fcf-8e6c-0db88e551569",
                "failure_signature": "expected graceful invalid-input handling",
                "source": "executor",
                "status": "failed",
                "tests_failed": 1,
                "tests_passed": 4
            },
            "created_at": "2026-04-14T20:40:43.840207Z"
        },
        {
            "id": "0953967b-40a1-4531-abf3-39210505aa19",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "c6bbfbd3-0f1b-4fcf-8e6c-0db88e551569"
            },
            "created_at": "2026-04-14T20:40:43.854967Z"
        },
        {
            "id": "6e244d89-644c-42d9-a4ea-990e404c1659",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:43.865660Z"
        },
        {
            "id": "ac1b35d1-8195-4d79-95fb-8b0c7fe0bf48",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "b45d24aa8f5e43441081170cd77b6eee32380a9ba4f6c7ecd6b4d1323e1c39cb",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_signature": "expected graceful invalid-input handling",
                "repair_brief_id": "f558530c-be96-41ec-91fc-0b63d3d58341",
                "repair_brief_version": 3,
                "root_cause": "code",
                "source": "runtime_diagnostics",
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:40:43.884925Z"
        },
        {
            "id": "fadaa4ae-9c16-45ce-a4bb-a671914ba52e",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как code, переход к repair coding",
            "payload_json": {
                "loop_kind": "code_repair",
                "repair_brief_version": 3,
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:40:43.910538Z"
        },
        {
            "id": "d3411a3c-8a08-4f8a-a9f6-a6e2b2e70fe5",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по RepairBrief",
            "payload_json": {},
            "created_at": "2026-04-14T20:40:43.933041Z"
        },
        {
            "id": "cfbd2a3f-e4bc-4223-a221-5fbd8860e50d",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "completed",
            "summary": "Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            "payload_json": {
                "code_candidate_id": "27781708-cdac-4c9d-80d8-6b6f76c3f1d1",
                "version": 4
            },
            "created_at": "2026-04-14T20:41:06.065357Z"
        },
        {
            "id": "f7368df1-c41e-4349-9286-994dea6f01a8",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Исправленный код готов, переход к повторному исполнению",
            "payload_json": {
                "code_candidate_version": 4
            },
            "created_at": "2026-04-14T20:41:06.074092Z"
        },
        {
            "id": "5f96914b-2e38-4781-b434-3d462b6f074c",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:06.083877Z"
        },
        {
            "id": "e6bdfcd9-24f0-447b-b2d0-1ae2244cde1a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "6e5b3e3c-1d61-456a-987e-a21a2c3698ad",
                "failure_signature": "expected graceful invalid-input handling",
                "source": "executor",
                "status": "failed",
                "tests_failed": 1,
                "tests_passed": 4
            },
            "created_at": "2026-04-14T20:41:06.103292Z"
        },
        {
            "id": "a4ebdbd6-79cb-4d5f-a89a-ae9117e0e0f7",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "6e5b3e3c-1d61-456a-987e-a21a2c3698ad"
            },
            "created_at": "2026-04-14T20:41:06.117237Z"
        },
        {
            "id": "49fc2d30-8ade-4d60-8ae3-c5f78182eb75",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:06.127278Z"
        },
        {
            "id": "0dbd866e-4c63-4e49-a5db-1a31222e5765",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "8b649808cbe3b3aa3266455a0b8ccd7cfb33746890b430b0f8c8ea7c7e660ef0",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_signature": "expected graceful invalid-input handling",
                "repair_brief_id": "d44f349c-f31d-48a0-8719-b8344bbb0a55",
                "repair_brief_version": 4,
                "root_cause": "code",
                "source": "runtime_diagnostics",
                "strategy_level": 2
            },
            "created_at": "2026-04-14T20:41:06.147232Z"
        },
        {
            "id": "84cb5b1f-0441-4179-9a60-7b48b221f9ed",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как code, переход к repair coding",
            "payload_json": {
                "loop_kind": "code_repair",
                "repair_brief_version": 4,
                "strategy_level": 2
            },
            "created_at": "2026-04-14T20:41:06.161987Z"
        },
        {
            "id": "d10255fe-178b-444f-97d6-9a0f16a53487",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по RepairBrief",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:06.171960Z"
        },
        {
            "id": "769aaeea-a266-46d2-b7fc-ddc293509bce",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "completed",
            "summary": "Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            "payload_json": {
                "code_candidate_id": "6546e9a7-e520-4e5a-9f97-0f496a033f7e",
                "version": 5
            },
            "created_at": "2026-04-14T20:41:28.973494Z"
        },
        {
            "id": "5a0328f2-ffa5-4af0-9c04-148ca1ba6cd0",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Исправленный код готов, переход к повторному исполнению",
            "payload_json": {
                "code_candidate_version": 5
            },
            "created_at": "2026-04-14T20:41:28.982293Z"
        },
        {
            "id": "1f1390d5-d26d-4369-838a-2100e6c426a3",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:28.992602Z"
        },
        {
            "id": "fe5fcdf0-75ae-494f-8817-7594ad235e82",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "0021ac51-0267-44eb-bb8b-53be93f8a5c4",
                "failure_signature": "expected graceful invalid-input handling",
                "source": "executor",
                "status": "failed",
                "tests_failed": 1,
                "tests_passed": 4
            },
            "created_at": "2026-04-14T20:41:29.013865Z"
        },
        {
            "id": "5aa17a5c-a75b-43ea-b550-55dc6cd275d2",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "0021ac51-0267-44eb-bb8b-53be93f8a5c4"
            },
            "created_at": "2026-04-14T20:41:29.027835Z"
        },
        {
            "id": "8b905a7d-e248-46c7-98d9-21c49a5b7e99",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:29.038247Z"
        },
        {
            "id": "cbdd3418-ae23-450d-aeb9-c99826d386cc",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "bc215811105b6f8184c60037c2fff68d873e417e9a546fb2009bd84dd9e1cc16",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_signature": "expected graceful invalid-input handling",
                "repair_brief_id": "054e6cc2-b750-45ec-8eca-1b4651cd9572",
                "repair_brief_version": 5,
                "root_cause": "code",
                "source": "runtime_diagnostics",
                "strategy_level": 3
            },
            "created_at": "2026-04-14T20:41:29.058566Z"
        },
        {
            "id": "d6f897b6-66fa-4cf2-9ce0-1a38ee0e88da",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как code, переход к repair coding",
            "payload_json": {
                "loop_kind": "code_repair",
                "repair_brief_version": 5,
                "strategy_level": 3
            },
            "created_at": "2026-04-14T20:41:29.072946Z"
        },
        {
            "id": "815b602f-bfb1-4c57-9990-c6c706b113d0",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Coder по RepairBrief",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:29.082531Z"
        },
        {
            "id": "5722da67-0c47-4e5d-8b5f-f7f72992027a",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_generation",
            "status": "completed",
            "summary": "Coder сгенерировал исправленный CodeCandidate по RepairBrief",
            "payload_json": {
                "code_candidate_id": "19e2f9c5-214d-44e7-8170-09452293a3e9",
                "version": 6
            },
            "created_at": "2026-04-14T20:41:51.427333Z"
        },
        {
            "id": "023bac07-a043-4247-a617-8dd389d17cc8",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "pending",
            "summary": "Исправленный код готов, переход к повторному исполнению",
            "payload_json": {
                "code_candidate_version": 6
            },
            "created_at": "2026-04-14T20:41:51.436210Z"
        },
        {
            "id": "911c48a7-10cc-4ae1-8693-641ec7aef815",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "in_progress",
            "summary": "Orchestrator отправляет suite в Executor",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:51.446708Z"
        },
        {
            "id": "8c37a6a7-0668-4abc-8a32-29dc7b408c82",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "execution",
            "status": "failed",
            "summary": "Executor завершил suite с ошибками",
            "payload_json": {
                "execution_id": "112daa5c-33a9-4333-bb17-00809268ab6f",
                "failure_signature": "expected graceful invalid-input handling",
                "source": "executor",
                "status": "failed",
                "tests_failed": 1,
                "tests_passed": 4
            },
            "created_at": "2026-04-14T20:41:51.466156Z"
        },
        {
            "id": "67af3a3e-4e42-41c2-9533-97f183a29c3c",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "pending",
            "summary": "Исполнение завершилось ошибками, переход к анализу ремонта",
            "payload_json": {
                "execution_id": "112daa5c-33a9-4333-bb17-00809268ab6f"
            },
            "created_at": "2026-04-14T20:41:51.480131Z"
        },
        {
            "id": "5d94ffe6-aee1-4f66-8381-e45ce2da04c1",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "in_progress",
            "summary": "Orchestrator анализирует результаты выполнения",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:51.490381Z"
        },
        {
            "id": "f3597dfb-cdd5-433b-827f-ed7f013e0e5d",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "repair_analysis",
            "status": "completed",
            "summary": "Сформирован RepairBrief по результатам выполнения",
            "payload_json": {
                "artifact_fingerprint": "8b649808cbe3b3aa3266455a0b8ccd7cfb33746890b430b0f8c8ea7c7e660ef0",
                "failure_fingerprint": "05e3c50a48e3593f47dcb803874e6365e98e3171f3bb279a054cb134d421a187",
                "failure_signature": "expected graceful invalid-input handling",
                "repair_brief_id": "627419b0-bc98-4cfe-826e-7e6cb6d6ed54",
                "repair_brief_version": 6,
                "root_cause": "test_plan",
                "source": "repair_strategy_escalation",
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:41:51.512075Z"
        },
        {
            "id": "62381a6d-b6cb-40d2-8453-8e8bbc18e82e",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_plan_generation",
            "status": "pending",
            "summary": "Проблема классифицирована как test_plan, план тестов будет пересобран",
            "payload_json": {
                "loop_kind": "test_regeneration",
                "regeneration_brief_id": "4dd03f8a-d5c7-4f0a-97aa-1ae3be8ef06f",
                "repair_brief_version": 6,
                "strategy_level": 1
            },
            "created_at": "2026-04-14T20:41:51.531083Z"
        },
        {
            "id": "3c8e06e3-de77-4dff-9643-0c958fe29aab",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "stage": "test_plan_generation",
            "status": "in_progress",
            "summary": "Orchestrator запускает Test Planner",
            "payload_json": {},
            "created_at": "2026-04-14T20:41:51.540985Z"
        }
    ],
    "execution_runs": [
        {
            "id": "0320a778-faef-4c3f-9c7c-4fee0b531860",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "7db42656-8b69-458b-842c-15d88f20fcef",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "e2a704ac-b431-4572-af7d-55d049592365",
                "duration_ms": 16,
                "execution_id": "7db42656-8b69-458b-842c-15d88f20fcef",
                "failures": [
                    {
                        "actual": "candidate is not idempotent because second run errored",
                        "case_id": "TP-005",
                        "expected": null,
                        "kind": "assertion_failure"
                    }
                ],
                "runtime_errors": [
                    {
                        "case_id": "TP-001",
                        "message": "[string \"cleanedResult\"]:2: syntax error near 'local'",
                        "stderr_excerpt": "[string \"cleanedResult\"]:2: syntax error near 'local'"
                    }
                ],
                "status": "failed",
                "stderr": "[preflight:cleanedResult:luac:stderr]\n/usr/local/bin/luac5.5: cleanedResult.lua:2: syntax error near 'local'\nFAIL TP-001 Базовый happy path: [string \"cleanedResult\"]:2: syntax error near 'local'\nFAIL TP-005 Повторный запуск дает тот же observable result: candidate is not idempotent because second run errored",
                "stdout": "PASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array\nPASS TP-004 Формат выхода соответствует контракту\nSUMMARY passed=3 failed=2 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 2,
                "tests_passed": 3,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:39:44.612737Z"
        },
        {
            "id": "9bbc011a-2ef0-4ae0-b1f5-6300eae448ae",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "fbf10dfe-eff2-4dab-a0c8-898094ff8c3e",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "80f94f77-f908-4650-b283-6348d38b68d7",
                "duration_ms": 6,
                "execution_id": "fbf10dfe-eff2-4dab-a0c8-898094ff8c3e",
                "failures": [
                    {
                        "actual": "candidate is not idempotent because second run errored",
                        "case_id": "TP-005",
                        "expected": null,
                        "kind": "assertion_failure"
                    }
                ],
                "runtime_errors": [
                    {
                        "case_id": "TP-001",
                        "message": "[string \"cleanedResult\"]:3: syntax error near 'local'",
                        "stderr_excerpt": "[string \"cleanedResult\"]:3: syntax error near 'local'"
                    }
                ],
                "status": "failed",
                "stderr": "[preflight:cleanedResult:luac:stderr]\n/usr/local/bin/luac5.5: cleanedResult.lua:3: syntax error near 'local'\nFAIL TP-001 Базовый happy path: [string \"cleanedResult\"]:3: syntax error near 'local'\nFAIL TP-005 Повторный запуск дает тот же observable result: candidate is not idempotent because second run errored",
                "stdout": "PASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array\nPASS TP-004 Формат выхода соответствует контракту\nSUMMARY passed=3 failed=2 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 2,
                "tests_passed": 3,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:40:18.927119Z"
        },
        {
            "id": "5f1984d6-b694-4d5b-b76c-024576660f32",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "c6bbfbd3-0f1b-4fcf-8e6c-0db88e551569",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "b9f55545-aeeb-4ae9-a04c-21cbbf97db6f",
                "duration_ms": 7,
                "execution_id": "c6bbfbd3-0f1b-4fcf-8e6c-0db88e551569",
                "failures": [],
                "runtime_errors": [
                    {
                        "case_id": "TP-003",
                        "message": "expected graceful invalid-input handling",
                        "stderr_excerpt": "expected graceful invalid-input handling"
                    }
                ],
                "status": "failed",
                "stderr": "FAIL TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array: expected graceful invalid-input handling",
                "stdout": "PASS TP-001 Базовый happy path\nPASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-004 Формат выхода соответствует контракту\nPASS TP-005 Повторный запуск дает тот же observable result\nSUMMARY passed=4 failed=1 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 1,
                "tests_passed": 4,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:40:43.835640Z"
        },
        {
            "id": "c027e5e1-bfba-483b-a88d-695d006c2204",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "6e5b3e3c-1d61-456a-987e-a21a2c3698ad",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "27781708-cdac-4c9d-80d8-6b6f76c3f1d1",
                "duration_ms": 6,
                "execution_id": "6e5b3e3c-1d61-456a-987e-a21a2c3698ad",
                "failures": [],
                "runtime_errors": [
                    {
                        "case_id": "TP-003",
                        "message": "expected graceful invalid-input handling",
                        "stderr_excerpt": "expected graceful invalid-input handling"
                    }
                ],
                "status": "failed",
                "stderr": "FAIL TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array: expected graceful invalid-input handling",
                "stdout": "PASS TP-001 Базовый happy path\nPASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-004 Формат выхода соответствует контракту\nPASS TP-005 Повторный запуск дает тот же observable result\nSUMMARY passed=4 failed=1 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 1,
                "tests_passed": 4,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:41:06.098665Z"
        },
        {
            "id": "8a272d7c-f9cd-49fe-a472-8baca4e97e6b",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "0021ac51-0267-44eb-bb8b-53be93f8a5c4",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "6546e9a7-e520-4e5a-9f97-0f496a033f7e",
                "duration_ms": 7,
                "execution_id": "0021ac51-0267-44eb-bb8b-53be93f8a5c4",
                "failures": [],
                "runtime_errors": [
                    {
                        "case_id": "TP-003",
                        "message": "expected graceful invalid-input handling",
                        "stderr_excerpt": "expected graceful invalid-input handling"
                    }
                ],
                "status": "failed",
                "stderr": "FAIL TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array: expected graceful invalid-input handling",
                "stdout": "PASS TP-001 Базовый happy path\nPASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-004 Формат выхода соответствует контракту\nPASS TP-005 Повторный запуск дает тот же observable result\nSUMMARY passed=4 failed=1 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 1,
                "tests_passed": 4,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:41:29.008706Z"
        },
        {
            "id": "3c6b4615-bb8d-4986-bede-30244433b243",
            "job_id": "38b5c51a-25c1-4c45-b4a0-09021287a8bf",
            "execution_id": "112daa5c-33a9-4333-bb17-00809268ab6f",
            "status": "failed",
            "payload_json": {
                "code_candidate_id": "19e2f9c5-214d-44e7-8170-09452293a3e9",
                "duration_ms": 7,
                "execution_id": "112daa5c-33a9-4333-bb17-00809268ab6f",
                "failures": [],
                "runtime_errors": [
                    {
                        "case_id": "TP-003",
                        "message": "expected graceful invalid-input handling",
                        "stderr_excerpt": "expected graceful invalid-input handling"
                    }
                ],
                "status": "failed",
                "stderr": "FAIL TP-003 Значение по пути wf.vars.RESTbody.result не соответствует типу array: expected graceful invalid-input handling",
                "stdout": "PASS TP-001 Базовый happy path\nPASS TP-002 Поле wf.vars.RESTbody.result отсутствует\nPASS TP-004 Формат выхода соответствует контракту\nPASS TP-005 Повторный запуск дает тот же observable result\nSUMMARY passed=4 failed=1 total=5",
                "test_suite_id": "3544abc9-8645-40e9-8c78-3c49bbf36808",
                "tests_failed": 1,
                "tests_passed": 4,
                "tests_total": 5
            },
            "created_at": "2026-04-14T20:41:51.461705Z"
        }
    ],
    "retrieval_hits": [],
    "clarifications": []
}  
  
  
  
