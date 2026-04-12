"""Canonical fingerprints for no-progress detection across pipeline artifacts."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from skebot_core.schemas import (
    CodeCandidate,
    Contract,
    ExecutionResult,
    GeneratedTestSuite,
    RegenerationBrief,
    RepairBrief,
    ReviewDecision,
    TestPlan,
)


WHITESPACE_RE = re.compile(r"\s+")
LINE_NUMBER_RE = re.compile(r":\d+(?::\d+)?")
HEX_POINTER_RE = re.compile(r"0x[0-9a-fA-F]+")


def fingerprint_contract(contract: Contract | dict[str, Any]) -> str:
    payload = _model_payload(contract)
    normalized = {
        "goal": _normalize_text(payload.get("goal")),
        "expected_behavior": _normalize_text_list(payload.get("expected_behavior", [])),
        "inputs": sorted(
            [
                {
                    "name": _normalize_text(item.get("name")),
                    "path": _normalize_text(item.get("path")),
                    "source": _normalize_text(item.get("source")),
                    "type": _normalize_text(item.get("type")),
                    "required": bool(item.get("required")),
                }
                for item in payload.get("inputs", [])
            ],
            key=lambda item: (item["path"], item["name"]),
        ),
        "outputs": sorted(
            [
                {
                    "name": _normalize_text(item.get("name")),
                    "format": _normalize_text(item.get("format")),
                    "value_type": _normalize_text(item.get("value_type")),
                }
                for item in payload.get("outputs", [])
            ],
            key=lambda item: item["name"],
        ),
        "constraints": _normalize_text_list(payload.get("constraints", [])),
        "edge_cases": _normalize_text_list(payload.get("edge_cases", [])),
        "acceptance_criteria": _normalize_text_list(payload.get("acceptance_criteria", [])),
        "missing_information": _normalize_text_list(payload.get("missing_information", [])),
        "clarification_questions": _normalize_text_list(payload.get("clarification_questions", [])),
        "incomplete_task": bool(payload.get("incomplete_task")),
    }
    return _hash_payload(normalized)


def fingerprint_review_decision(review: ReviewDecision | dict[str, Any]) -> str:
    payload = _model_payload(review)
    normalized = {
        "artifact_type": _normalize_text(payload.get("artifact_type")),
        "decision": _normalize_text(payload.get("decision")),
        "reason_codes": _normalize_text_list(payload.get("reason_codes", [])),
        "missing_requirements": _normalize_text_list(payload.get("missing_requirements", [])),
        "hallucinated_requirements": _normalize_text_list(payload.get("hallucinated_requirements", [])),
        "weakened_requirements": _normalize_text_list(payload.get("weakened_requirements", [])),
        "clarification_questions": _normalize_text_list(payload.get("clarification_questions", [])),
    }
    return _hash_payload(normalized)


def fingerprint_test_plan(test_plan: TestPlan | dict[str, Any]) -> str:
    payload = _model_payload(test_plan)
    normalized_cases = [
        {
            "title": _normalize_text(case.get("title")),
            "kind": _normalize_text(case.get("kind")),
            "purpose": _normalize_text(case.get("purpose")),
            "input_setup": _sort_nested_dicts(case.get("input_setup", {})),
            "expected_observable": _sort_nested_dicts(case.get("expected_observable", {})),
            "oracle_type": _normalize_text(case.get("oracle_type")),
            "priority": _normalize_text(case.get("priority")),
        }
        for case in payload.get("cases", [])
    ]
    normalized = {
        "coverage_summary": _sort_nested_dicts(payload.get("coverage_summary", {})),
        "cases": sorted(
            normalized_cases,
            key=lambda case: json.dumps(case, ensure_ascii=False, sort_keys=True),
        ),
    }
    return _hash_payload(normalized)


def fingerprint_generated_test_suite(test_suite: GeneratedTestSuite | dict[str, Any]) -> str:
    payload = _model_payload(test_suite)
    normalized = {
        "runtime": _normalize_text(payload.get("runtime")),
        "entrypoint": _normalize_text(payload.get("entrypoint")),
        "files": sorted(
            [
                {
                    "path": _normalize_text(file_payload.get("path")),
                    "kind": _normalize_text(file_payload.get("kind")),
                    "content": _normalize_code_blob(file_payload.get("content", "")),
                }
                for file_payload in payload.get("files", [])
            ],
            key=lambda item: item["path"],
        ),
    }
    return _hash_payload(normalized)


def fingerprint_code_candidate(candidate: CodeCandidate | dict[str, Any]) -> str:
    payload = _model_payload(candidate)
    normalized = {
        "mode": _normalize_text(payload.get("mode")),
        "interface_summary": {
            "output_binding_keys": sorted(payload.get("interface_summary", {}).get("output_binding_keys", []))
        },
        "code": _normalize_candidate_code(payload.get("code", "")),
    }
    return _hash_payload(normalized)


def fingerprint_execution_result(execution_result: ExecutionResult | dict[str, Any]) -> str:
    payload = _model_payload(execution_result)
    normalized = {
        "status": _normalize_text(payload.get("status")),
        "tests_total": int(payload.get("tests_total", 0)),
        "tests_passed": int(payload.get("tests_passed", 0)),
        "tests_failed": int(payload.get("tests_failed", 0)),
        "runtime_errors": sorted(
            [
                {
                    "case_id": _normalize_text(item.get("case_id")),
                    "message": _normalize_error_text(item.get("message")),
                    "stderr_excerpt": _normalize_error_text(item.get("stderr_excerpt")),
                }
                for item in payload.get("runtime_errors", [])
            ],
            key=lambda item: (item["case_id"], item["message"], item["stderr_excerpt"]),
        ),
        "failures": sorted(
            [
                {
                    "case_id": _normalize_text(item.get("case_id")),
                    "kind": _normalize_text(item.get("kind")),
                    "expected": _normalize_error_text(item.get("expected")),
                    "actual": _normalize_error_text(item.get("actual")),
                }
                for item in payload.get("failures", [])
            ],
            key=lambda item: (item["case_id"], item["kind"], item["expected"], item["actual"]),
        ),
        "stdout": _normalize_error_text(payload.get("stdout")),
        "stderr": _normalize_error_text(payload.get("stderr")),
    }
    return _hash_payload(normalized)


def fingerprint_repair_brief(repair_brief: RepairBrief | dict[str, Any]) -> str:
    payload = _model_payload(repair_brief)
    normalized = {
        "root_cause": _normalize_text(payload.get("suspected_root_cause")),
        "failure_fingerprint": _normalize_error_text(payload.get("failure_fingerprint")),
        "failure_kinds": _normalize_text_list(payload.get("failure_kinds", [])),
        "affected_case_ids": _normalize_text_list(payload.get("affected_case_ids", [])),
        "affected_output_keys": _normalize_text_list(payload.get("affected_output_keys", [])),
        "suspected_input_paths": _normalize_text_list(payload.get("suspected_input_paths", [])),
        "suggested_strategy": _normalize_text(payload.get("suggested_strategy")),
        "observed_failures": _normalize_text_list(payload.get("observed_failures", [])),
        "fix_targets": _normalize_text_list(payload.get("fix_targets", [])),
        "do_not_change": _normalize_text_list(payload.get("do_not_change", [])),
        "can_be_solved_without_user": bool(payload.get("can_be_solved_without_user")),
        "clarification_questions": _normalize_text_list(payload.get("clarification_questions", [])),
    }
    return _hash_payload(normalized)


def fingerprint_regeneration_brief(regeneration_brief: RegenerationBrief | dict[str, Any]) -> str:
    payload = _model_payload(regeneration_brief)
    normalized = {
        "target_artifact_type": _normalize_text(payload.get("target_artifact_type")),
        "target_artifact_version": int(payload.get("target_artifact_version", 0)),
        "source_stage": _normalize_text(payload.get("source_stage")),
        "reason_codes": _normalize_text_list(payload.get("reason_codes", [])),
        "missing_requirements": _normalize_text_list(payload.get("missing_requirements", [])),
        "hallucinated_requirements": _normalize_text_list(payload.get("hallucinated_requirements", [])),
        "weakened_requirements": _normalize_text_list(payload.get("weakened_requirements", [])),
        "clarification_questions": _normalize_text_list(payload.get("clarification_questions", [])),
        "review_fingerprint": _normalize_text(payload.get("review_fingerprint")),
        "required_changes": _normalize_text_list(payload.get("required_changes", [])),
        "do_not_repeat": _normalize_text_list(payload.get("do_not_repeat", [])),
    }
    return _hash_payload(normalized)


def _model_payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return dict(value)


def _normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return WHITESPACE_RE.sub(" ", text)


def _normalize_error_text(value: Any) -> str:
    text = _normalize_text(value)
    if not text:
        return ""
    text = HEX_POINTER_RE.sub("0xADDR", text)
    text = LINE_NUMBER_RE.sub(":N", text)
    for marker in ("stack traceback:", "stack trace"):
        if marker in text:
            text = text.split(marker, 1)[0].strip()
    return text


def _normalize_text_list(values: list[Any]) -> list[str]:
    normalized = sorted({_normalize_text(value) for value in values if _normalize_text(value)})
    return normalized


def _normalize_code_blob(value: Any) -> str:
    return WHITESPACE_RE.sub(" ", str(value).strip())


def _normalize_candidate_code(value: Any) -> Any:
    text = str(value).strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return _normalize_code_blob(text)
    if not isinstance(payload, dict):
        return _normalize_code_blob(text)
    return {
        key: _normalize_code_blob(nested)
        for key, nested in sorted(payload.items(), key=lambda item: item[0])
    }


def _sort_nested_dicts(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sort_nested_dicts(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_sort_nested_dicts(item) for item in value]
    return value


def _hash_payload(payload: Any) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


__all__ = [
    "fingerprint_code_candidate",
    "fingerprint_contract",
    "fingerprint_execution_result",
    "fingerprint_generated_test_suite",
    "fingerprint_regeneration_brief",
    "fingerprint_repair_brief",
    "fingerprint_review_decision",
    "fingerprint_test_plan",
]
