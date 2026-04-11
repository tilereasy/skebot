"""SQLite-backed artifact store for orchestration history."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Iterator
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt

from skebot_core.schemas import AgentEventStatus, ComplexityLevel, ExecutionStatus, WorkflowStage


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_datetime(value: datetime | None) -> datetime:
    if value is None:
        return _utcnow()
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime values stored in Artifact Store must be timezone-aware")
    return value


def _normalize_uuid(value: UUID | str | None) -> str:
    if value is None:
        return str(uuid4())
    if isinstance(value, UUID):
        return str(value)
    return str(UUID(str(value)))


def _json_default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, datetime):
        return _ensure_datetime(value).isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=_json_default)


def _from_json(value: str) -> Any:
    return json.loads(value)


class StoreModel(BaseModel):
    """Base model for store records."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ArtifactStoreConfig(StoreModel):
    """Runtime config for the artifact store."""

    database_path: str = "/tmp/skebot_artifact_store.sqlite3"

    @classmethod
    def from_env(cls) -> ArtifactStoreConfig:
        return cls(database_path=os.getenv("ARTIFACT_STORE_PATH", cls.model_fields["database_path"].default))


class StoredSession(StoreModel):
    id: UUID
    created_at: datetime
    ui_settings_json: dict[str, Any]


class StoredJob(StoreModel):
    id: UUID
    session_id: UUID
    status: AgentEventStatus
    current_stage: WorkflowStage
    iteration_count: NonNegativeInt
    complexity_level: ComplexityLevel | None = None
    created_at: datetime
    updated_at: datetime


class StoredArtifact(StoreModel):
    id: UUID
    job_id: UUID
    artifact_type: str = Field(min_length=1)
    version: PositiveInt
    payload_json: Any
    created_at: datetime


class StoredEvent(StoreModel):
    id: UUID
    job_id: UUID
    stage: WorkflowStage
    status: AgentEventStatus
    summary: str = Field(min_length=1)
    payload_json: Any
    created_at: datetime


class StoredExecutionRun(StoreModel):
    id: UUID
    job_id: UUID
    execution_id: UUID | None = None
    status: ExecutionStatus | None = None
    payload_json: Any
    created_at: datetime


class StoredRetrievalHit(StoreModel):
    id: UUID
    job_id: UUID
    source_ref: str | None = None
    score: float | None = None
    payload_json: Any
    created_at: datetime


class JobHistory(StoreModel):
    session: StoredSession
    job: StoredJob
    artifacts: list[StoredArtifact]
    events: list[StoredEvent]
    execution_runs: list[StoredExecutionRun] = Field(default_factory=list)
    retrieval_hits: list[StoredRetrievalHit] = Field(default_factory=list)


class ArtifactStoreError(RuntimeError):
    """Base error for store operations."""


class ArtifactStoreNotFoundError(ArtifactStoreError):
    """Raised when a session or job cannot be found."""


class SQLiteArtifactStore:
    """Simple SQLite-backed artifact store."""

    def __init__(self, config: ArtifactStoreConfig | None = None) -> None:
        self._config = config or ArtifactStoreConfig.from_env()
        self._db_path = Path(self._config.database_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self.ensure_schema()

    @property
    def database_path(self) -> Path:
        return self._db_path

    @classmethod
    def from_env(cls) -> SQLiteArtifactStore:
        return cls(ArtifactStoreConfig.from_env())

    def ensure_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    ui_settings_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT NOT NULL,
                    iteration_count INTEGER NOT NULL CHECK(iteration_count >= 0),
                    complexity_level TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    artifact_type TEXT NOT NULL,
                    version INTEGER NOT NULL CHECK(version > 0),
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE,
                    UNIQUE(job_id, artifact_type, version)
                );

                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS execution_runs (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    execution_id TEXT,
                    status TEXT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS retrieval_hits (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    source_ref TEXT,
                    score REAL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_session_id ON jobs(session_id);
                CREATE INDEX IF NOT EXISTS idx_artifacts_job_created_at ON artifacts(job_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_events_job_created_at ON events(job_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_execution_runs_job_created_at ON execution_runs(job_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_retrieval_hits_job_created_at ON retrieval_hits(job_id, created_at);
                """
            )

    def create_session(
        self,
        ui_settings: BaseModel | dict[str, Any],
        *,
        session_id: UUID | str | None = None,
        created_at: datetime | None = None,
    ) -> StoredSession:
        record = StoredSession(
            id=_normalize_uuid(session_id),
            created_at=_ensure_datetime(created_at),
            ui_settings_json=self._normalize_payload(ui_settings),
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions (id, created_at, ui_settings_json)
                VALUES (?, ?, ?)
                """,
                (
                    str(record.id),
                    record.created_at.isoformat(),
                    _to_json(record.ui_settings_json),
                ),
            )
        return record

    def get_session(self, session_id: UUID | str) -> StoredSession:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, created_at, ui_settings_json FROM sessions WHERE id = ?",
                (str(UUID(str(session_id))),),
            ).fetchone()
        if row is None:
            raise ArtifactStoreNotFoundError(f"Session {session_id} was not found")
        return self._session_from_row(row)

    def create_job(
        self,
        session_id: UUID | str,
        *,
        status: AgentEventStatus = AgentEventStatus.PENDING,
        current_stage: WorkflowStage = WorkflowStage.TASK_INTAKE,
        iteration_count: int = 0,
        complexity_level: ComplexityLevel | None = None,
        job_id: UUID | str | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> StoredJob:
        created = _ensure_datetime(created_at)
        updated = _ensure_datetime(updated_at or created)
        record = StoredJob(
            id=_normalize_uuid(job_id),
            session_id=str(UUID(str(session_id))),
            status=status,
            current_stage=current_stage,
            iteration_count=iteration_count,
            complexity_level=complexity_level,
            created_at=created,
            updated_at=updated,
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO jobs (
                    id, session_id, status, current_stage, iteration_count,
                    complexity_level, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.id),
                    str(record.session_id),
                    record.status.value,
                    record.current_stage.value,
                    record.iteration_count,
                    record.complexity_level.value if record.complexity_level else None,
                    record.created_at.isoformat(),
                    record.updated_at.isoformat(),
                ),
            )
        return record

    def update_job(
        self,
        job_id: UUID | str,
        *,
        status: AgentEventStatus | None = None,
        current_stage: WorkflowStage | None = None,
        iteration_count: int | None = None,
        complexity_level: ComplexityLevel | None = None,
        updated_at: datetime | None = None,
    ) -> StoredJob:
        existing = self.get_job(job_id)
        record = StoredJob(
            id=existing.id,
            session_id=existing.session_id,
            status=status or existing.status,
            current_stage=current_stage or existing.current_stage,
            iteration_count=existing.iteration_count if iteration_count is None else iteration_count,
            complexity_level=complexity_level if complexity_level is not None else existing.complexity_level,
            created_at=existing.created_at,
            updated_at=_ensure_datetime(updated_at),
        )
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE jobs
                SET status = ?, current_stage = ?, iteration_count = ?,
                    complexity_level = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    record.status.value,
                    record.current_stage.value,
                    record.iteration_count,
                    record.complexity_level.value if record.complexity_level else None,
                    record.updated_at.isoformat(),
                    str(record.id),
                ),
            )
        return record

    def get_job(self, job_id: UUID | str) -> StoredJob:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, session_id, status, current_stage, iteration_count,
                       complexity_level, created_at, updated_at
                FROM jobs
                WHERE id = ?
                """,
                (str(UUID(str(job_id))),),
            ).fetchone()
        if row is None:
            raise ArtifactStoreNotFoundError(f"Job {job_id} was not found")
        return self._job_from_row(row)

    def list_session_jobs(self, session_id: UUID | str) -> list[StoredJob]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, session_id, status, current_stage, iteration_count,
                       complexity_level, created_at, updated_at
                FROM jobs
                WHERE session_id = ?
                ORDER BY created_at ASC
                """,
                (str(UUID(str(session_id))),),
            ).fetchall()
        return [self._job_from_row(row) for row in rows]

    def save_artifact(
        self,
        job_id: UUID | str,
        artifact_type: str,
        payload: Any,
        *,
        version: int | None = None,
        artifact_id: UUID | str | None = None,
        created_at: datetime | None = None,
    ) -> StoredArtifact:
        job_key = str(UUID(str(job_id)))
        created = _ensure_datetime(created_at)
        normalized_payload = self._normalize_payload(payload)

        with self._connect() as connection:
            if version is None:
                version = self._infer_artifact_version(normalized_payload)
            if version is None:
                row = connection.execute(
                    """
                    SELECT COALESCE(MAX(version), 0) + 1
                    FROM artifacts
                    WHERE job_id = ? AND artifact_type = ?
                    """,
                    (job_key, artifact_type),
                ).fetchone()
                version = int(row[0])

            record = StoredArtifact(
                id=_normalize_uuid(artifact_id),
                job_id=job_key,
                artifact_type=artifact_type,
                version=version,
                payload_json=normalized_payload,
                created_at=created,
            )
            connection.execute(
                """
                INSERT INTO artifacts (id, job_id, artifact_type, version, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.id),
                    str(record.job_id),
                    record.artifact_type,
                    record.version,
                    _to_json(record.payload_json),
                    record.created_at.isoformat(),
                ),
            )
        return record

    def list_job_artifacts(
        self,
        job_id: UUID | str,
        *,
        artifact_type: str | None = None,
    ) -> list[StoredArtifact]:
        query = """
            SELECT id, job_id, artifact_type, version, payload_json, created_at
            FROM artifacts
            WHERE job_id = ?
        """
        params: list[Any] = [str(UUID(str(job_id)))]
        if artifact_type is not None:
            query += " AND artifact_type = ?"
            params.append(artifact_type)
        query += " ORDER BY artifact_type ASC, version ASC, created_at ASC"

        with self._connect() as connection:
            rows = connection.execute(query, tuple(params)).fetchall()
        return [self._artifact_from_row(row) for row in rows]

    def append_event(
        self,
        job_id: UUID | str,
        *,
        stage: WorkflowStage,
        status: AgentEventStatus,
        summary: str,
        payload: Any = None,
        event_id: UUID | str | None = None,
        created_at: datetime | None = None,
    ) -> StoredEvent:
        record = StoredEvent(
            id=_normalize_uuid(event_id),
            job_id=str(UUID(str(job_id))),
            stage=stage,
            status=status,
            summary=summary,
            payload_json=self._normalize_payload(payload),
            created_at=_ensure_datetime(created_at),
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO events (id, job_id, stage, status, summary, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.id),
                    str(record.job_id),
                    record.stage.value,
                    record.status.value,
                    record.summary,
                    _to_json(record.payload_json),
                    record.created_at.isoformat(),
                ),
            )
        return record

    def list_job_events(self, job_id: UUID | str) -> list[StoredEvent]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, job_id, stage, status, summary, payload_json, created_at
                FROM events
                WHERE job_id = ?
                ORDER BY created_at ASC
                """,
                (str(UUID(str(job_id))),),
            ).fetchall()
        return [self._event_from_row(row) for row in rows]

    def save_execution_run(
        self,
        job_id: UUID | str,
        payload: Any,
        *,
        execution_run_id: UUID | str | None = None,
        execution_id: UUID | str | None = None,
        status: ExecutionStatus | None = None,
        created_at: datetime | None = None,
    ) -> StoredExecutionRun:
        normalized_payload = self._normalize_payload(payload)
        if execution_id is None and isinstance(payload, BaseModel) and hasattr(payload, "execution_id"):
            execution_id = getattr(payload, "execution_id")
        if status is None and isinstance(payload, BaseModel) and hasattr(payload, "status"):
            maybe_status = getattr(payload, "status")
            if isinstance(maybe_status, ExecutionStatus):
                status = maybe_status
        record = StoredExecutionRun(
            id=_normalize_uuid(execution_run_id),
            job_id=str(UUID(str(job_id))),
            execution_id=str(UUID(str(execution_id))) if execution_id is not None else None,
            status=status,
            payload_json=normalized_payload,
            created_at=_ensure_datetime(created_at),
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO execution_runs (id, job_id, execution_id, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.id),
                    str(record.job_id),
                    str(record.execution_id) if record.execution_id is not None else None,
                    record.status.value if record.status is not None else None,
                    _to_json(record.payload_json),
                    record.created_at.isoformat(),
                ),
            )
        return record

    def list_execution_runs(self, job_id: UUID | str) -> list[StoredExecutionRun]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, job_id, execution_id, status, payload_json, created_at
                FROM execution_runs
                WHERE job_id = ?
                ORDER BY created_at ASC
                """,
                (str(UUID(str(job_id))),),
            ).fetchall()
        return [self._execution_run_from_row(row) for row in rows]

    def save_retrieval_hit(
        self,
        job_id: UUID | str,
        payload: Any,
        *,
        retrieval_hit_id: UUID | str | None = None,
        source_ref: str | None = None,
        score: float | None = None,
        created_at: datetime | None = None,
    ) -> StoredRetrievalHit:
        record = StoredRetrievalHit(
            id=_normalize_uuid(retrieval_hit_id),
            job_id=str(UUID(str(job_id))),
            source_ref=source_ref,
            score=score,
            payload_json=self._normalize_payload(payload),
            created_at=_ensure_datetime(created_at),
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO retrieval_hits (id, job_id, source_ref, score, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.id),
                    str(record.job_id),
                    record.source_ref,
                    record.score,
                    _to_json(record.payload_json),
                    record.created_at.isoformat(),
                ),
            )
        return record

    def list_retrieval_hits(self, job_id: UUID | str) -> list[StoredRetrievalHit]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, job_id, source_ref, score, payload_json, created_at
                FROM retrieval_hits
                WHERE job_id = ?
                ORDER BY created_at ASC
                """,
                (str(UUID(str(job_id))),),
            ).fetchall()
        return [self._retrieval_hit_from_row(row) for row in rows]

    def get_job_history(self, job_id: UUID | str) -> JobHistory:
        job = self.get_job(job_id)
        return JobHistory(
            session=self.get_session(job.session_id),
            job=job,
            artifacts=self.list_job_artifacts(job.id),
            events=self.list_job_events(job.id),
            execution_runs=self.list_execution_runs(job.id),
            retrieval_hits=self.list_retrieval_hits(job.id),
        )

    def _normalize_payload(self, payload: Any) -> Any:
        if isinstance(payload, BaseModel):
            return payload.model_dump(mode="json")
        return _from_json(_to_json(payload))

    def _infer_artifact_version(self, payload: Any) -> int | None:
        if isinstance(payload, dict):
            maybe_version = payload.get("version")
            if isinstance(maybe_version, int) and maybe_version > 0:
                return maybe_version
        return None

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._db_path)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _session_from_row(self, row: sqlite3.Row) -> StoredSession:
        return StoredSession(
            id=row["id"],
            created_at=row["created_at"],
            ui_settings_json=_from_json(row["ui_settings_json"]),
        )

    def _job_from_row(self, row: sqlite3.Row) -> StoredJob:
        return StoredJob(
            id=row["id"],
            session_id=row["session_id"],
            status=row["status"],
            current_stage=row["current_stage"],
            iteration_count=row["iteration_count"],
            complexity_level=row["complexity_level"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _artifact_from_row(self, row: sqlite3.Row) -> StoredArtifact:
        return StoredArtifact(
            id=row["id"],
            job_id=row["job_id"],
            artifact_type=row["artifact_type"],
            version=row["version"],
            payload_json=_from_json(row["payload_json"]),
            created_at=row["created_at"],
        )

    def _event_from_row(self, row: sqlite3.Row) -> StoredEvent:
        return StoredEvent(
            id=row["id"],
            job_id=row["job_id"],
            stage=row["stage"],
            status=row["status"],
            summary=row["summary"],
            payload_json=_from_json(row["payload_json"]),
            created_at=row["created_at"],
        )

    def _execution_run_from_row(self, row: sqlite3.Row) -> StoredExecutionRun:
        return StoredExecutionRun(
            id=row["id"],
            job_id=row["job_id"],
            execution_id=row["execution_id"],
            status=row["status"],
            payload_json=_from_json(row["payload_json"]),
            created_at=row["created_at"],
        )

    def _retrieval_hit_from_row(self, row: sqlite3.Row) -> StoredRetrievalHit:
        return StoredRetrievalHit(
            id=row["id"],
            job_id=row["job_id"],
            source_ref=row["source_ref"],
            score=row["score"],
            payload_json=_from_json(row["payload_json"]),
            created_at=row["created_at"],
        )


__all__ = [
    "ArtifactStoreConfig",
    "ArtifactStoreError",
    "ArtifactStoreNotFoundError",
    "JobHistory",
    "SQLiteArtifactStore",
    "StoredArtifact",
    "StoredEvent",
    "StoredExecutionRun",
    "StoredJob",
    "StoredRetrievalHit",
    "StoredSession",
]
