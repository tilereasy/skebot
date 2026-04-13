"""Clarification workflow for freezing and resuming jobs after user answers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from skebot_core.artifact_store import SQLiteArtifactStore
from skebot_core.schemas import (
    AgentEventStatus,
    ClarificationStatus,
    ClarificationRequest,
    ClarificationTurn,
    Contract,
    ReviewDecision,
    ReviewDecisionType,
    TaskEnvelope,
    WorkflowStage,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ClarificationWorkflowConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_envelope_artifact_type: str = "task_envelope"
    clarification_artifact_type: str = "clarification_request"
    default_asked_by: str = "reviewer"
    default_answered_by: str = "user"


class ClarificationAnswerSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    answers: list[str] = Field(min_length=1)
    answered_by: str = "user"


class ClarificationWorkflow:
    """Stores clarification Q/A and resumes the job with a new TaskEnvelope version."""

    def __init__(
        self,
        artifact_store: SQLiteArtifactStore,
        config: ClarificationWorkflowConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._config = config or ClarificationWorkflowConfig()

    def open_from_review(
        self,
        task: TaskEnvelope,
        contract: Contract,
        review: ReviewDecision,
        *,
        job_id: UUID | str,
        asked_by: str | None = None,
    ) -> ClarificationRequest:
        if review.decision != ReviewDecisionType.CLARIFY_USER or not review.needs_user_clarification:
            raise ValueError("review must require user clarification")
        if not review.clarification_questions:
            raise ValueError("review.clarification_questions must not be empty")

        asked_at = _utcnow()
        self._ensure_task_artifact(job_id, task)
        asked_by_value = asked_by or self._config.default_asked_by

        existing_requests = self._artifact_store.list_job_clarification_requests(job_id)
        for existing in existing_requests:
            if (
                existing.status == ClarificationStatus.PENDING
                and existing.contract_version == contract.version
                and existing.source_stage == WorkflowStage.CONTRACT_REVIEW
                and [entry.question for entry in existing.entries] == review.clarification_questions
            ):
                return ClarificationRequest(
                    clarification_id=existing.id,
                    task_id=existing.task_id,
                    contract_version=existing.contract_version,
                    source_stage=existing.source_stage,
                    asked_by=existing.entries[0].asked_by,
                    asked_at=existing.created_at,
                    questions=[entry.question for entry in existing.entries],
                    blocking=existing.blocking,
                )

        stored_request = self._artifact_store.create_clarification_request(
            job_id,
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            questions=review.clarification_questions,
            asked_by=asked_by_value,
            blocking=True,
            created_at=asked_at,
        )
        request = ClarificationRequest(
            clarification_id=stored_request.id,
            task_id=task.task_id,
            contract_version=contract.version,
            source_stage=WorkflowStage.CONTRACT_REVIEW,
            asked_by=asked_by_value,
            asked_at=asked_at,
            questions=review.clarification_questions,
            blocking=True,
        )
        self._artifact_store.save_artifact(
            job_id,
            self._config.clarification_artifact_type,
            request,
        )
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            current_stage=WorkflowStage.USER_CLARIFICATION,
        )
        self._artifact_store.append_event(
            job_id,
            stage=WorkflowStage.USER_CLARIFICATION,
            status=AgentEventStatus.WAITING_USER_CLARIFICATION,
            summary="Сформированы уточняющие вопросы для пользователя",
            payload={
                "clarification_id": str(request.clarification_id),
                "contract_version": contract.version,
                "questions": request.questions,
            },
            created_at=asked_at,
        )
        return request

    def submit_answers(
        self,
        task: TaskEnvelope,
        clarification_id: UUID | str,
        submission: ClarificationAnswerSubmission,
        *,
        job_id: UUID | str,
    ) -> TaskEnvelope:
        answered_at = _utcnow()
        self._ensure_task_artifact(job_id, task)
        stored_request = self._artifact_store.answer_clarification_request(
            clarification_id,
            answers=submission.answers,
            answered_by=submission.answered_by or self._config.default_answered_by,
            answered_at=answered_at,
        )

        updated_task = task.model_copy(deep=True)
        updated_task.created_at = answered_at
        updated_task.context.clarification_history.extend(
            [
                ClarificationTurn(
                    question=entry.question,
                    asked_by=entry.asked_by,
                    asked_at=entry.asked_at,
                    answer=entry.answer,
                    answered_by=entry.answered_by,
                    answered_at=entry.answered_at,
                    contract_version=stored_request.contract_version,
                    source_stage=stored_request.source_stage,
                )
                for entry in stored_request.entries
            ]
        )

        current_job = self._artifact_store.get_job(job_id)
        task_version = self._next_task_artifact_version(job_id)
        self._artifact_store.save_artifact(
            job_id,
            self._config.task_envelope_artifact_type,
            updated_task,
            version=task_version,
        )
        self._artifact_store.update_job(
            job_id,
            status=AgentEventStatus.PENDING,
            current_stage=WorkflowStage.CONTRACT_BUILD,
            iteration_count=current_job.iteration_count + 1,
        )
        self._artifact_store.append_event(
            job_id,
            stage=WorkflowStage.CONTRACT_BUILD,
            status=AgentEventStatus.PENDING,
            summary="Пользователь ответил на уточнения, job возвращен в Contract Builder",
            payload={
                "clarification_id": str(stored_request.id),
                "task_envelope_version": task_version,
                "answers": submission.answers,
            },
            created_at=answered_at,
        )
        return updated_task

    def list_clarification_requests(self, job_id: UUID | str) -> list[ClarificationRequest]:
        requests = self._artifact_store.list_job_clarification_requests(job_id)
        return [
            ClarificationRequest(
                clarification_id=request.id,
                task_id=request.task_id,
                contract_version=request.contract_version,
                source_stage=request.source_stage,
                asked_by=request.entries[0].asked_by,
                asked_at=request.created_at,
                questions=[entry.question for entry in request.entries],
                blocking=request.blocking,
            )
            for request in requests
        ]

    def _ensure_task_artifact(self, job_id: UUID | str, task: TaskEnvelope) -> int:
        existing = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.task_envelope_artifact_type)
        if existing:
            return existing[-1].version
        self._artifact_store.save_artifact(
            job_id,
            self._config.task_envelope_artifact_type,
            task,
            version=1,
        )
        return 1

    def _next_task_artifact_version(self, job_id: UUID | str) -> int:
        existing = self._artifact_store.list_job_artifacts(job_id, artifact_type=self._config.task_envelope_artifact_type)
        if not existing:
            return 1
        return existing[-1].version + 1


__all__ = [
    "ClarificationAnswerSubmission",
    "ClarificationWorkflow",
    "ClarificationWorkflowConfig",
]
