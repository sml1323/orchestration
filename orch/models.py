from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping


RUN_STATUSES = {"pending", "running", "waiting_input", "failed", "completed"}
TASK_STATUSES = {"queued", "running_step", "blocked", "failed", "completed"}
STEP_STATUSES = {"pending", "running", "waiting_input", "succeeded", "failed", "timed_out"}


def utc_now() -> str:
    return datetime.now(tz=UTC).isoformat()


def _coerce_path(value: str | Path) -> Path:
    if isinstance(value, Path):
        return value
    return Path(value)


@dataclass(slots=True)
class ArtifactContract:
    required_files: list[str]
    request_input_file: str = "request-input.json"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ArtifactContract":
        return cls(
            required_files=list(data.get("required_files", [])),
            request_input_file=str(data.get("request_input_file", "request-input.json")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "required_files": list(self.required_files),
            "request_input_file": self.request_input_file,
        }


@dataclass(slots=True)
class ProviderDefinition:
    name: str
    binary: str
    args: list[str] = field(default_factory=list)
    startup_delay: float = 1.0

    @classmethod
    def from_dict(cls, name: str, data: Mapping[str, Any]) -> "ProviderDefinition":
        return cls(
            name=name,
            binary=str(data.get("binary", name)),
            args=[str(item) for item in data.get("args", [])],
            startup_delay=float(data.get("startup_delay", 1.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "binary": self.binary,
            "args": list(self.args),
            "startup_delay": self.startup_delay,
        }


@dataclass(slots=True)
class StepDefinition:
    id: str
    kind: str
    provider: str | None
    prompt_file: Path | None
    artifact_contract: ArtifactContract
    commands: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TaskDefinition:
    task_id: str
    title: str
    source_docs: list[Path]
    worktree_branch: str
    inputs: dict[str, Any]


@dataclass(slots=True)
class RunManifest:
    run_id: str
    workspace: Path
    workflow: list[StepDefinition]
    tasks: list[TaskDefinition]
    providers: dict[str, ProviderDefinition]
    verify_commands: list[str] = field(default_factory=list)
    manifest_path: Path | None = None


@dataclass(slots=True)
class SessionRecord:
    session_id: str
    tmux_session_name: str
    provider: str
    command: list[str]
    working_dir: str
    log_file: str
    last_snapshot_file: str | None = None
    started_at: str = field(default_factory=utc_now)
    ended_at: str | None = None
    active: bool = True

    @classmethod
    def coerce(cls, value: "SessionRecord | Mapping[str, Any]") -> "SessionRecord":
        if isinstance(value, SessionRecord):
            return value
        return cls(
            session_id=str(value["session_id"]),
            tmux_session_name=str(value["tmux_session_name"]),
            provider=str(value["provider"]),
            command=[str(item) for item in value.get("command", [])],
            working_dir=str(value["working_dir"]),
            log_file=str(value["log_file"]),
            last_snapshot_file=value.get("last_snapshot_file"),
            started_at=str(value.get("started_at", utc_now())),
            ended_at=value.get("ended_at"),
            active=bool(value.get("active", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class StepState:
    id: str
    kind: str
    provider: str | None
    status: str
    prompt_file: str | None
    artifact_dir: str
    artifact_contract: ArtifactContract
    commands: list[str] = field(default_factory=list)
    rendered_prompt_file: str | None = None
    last_session: SessionRecord | None = None
    waiting_reason: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StepState":
        session = data.get("last_session")
        return cls(
            id=str(data["id"]),
            kind=str(data["kind"]),
            provider=data.get("provider"),
            status=str(data["status"]),
            prompt_file=data.get("prompt_file"),
            artifact_dir=str(data["artifact_dir"]),
            artifact_contract=ArtifactContract.from_dict(data["artifact_contract"]),
            commands=[str(item) for item in data.get("commands", [])],
            rendered_prompt_file=data.get("rendered_prompt_file"),
            last_session=SessionRecord.coerce(session) if session else None,
            waiting_reason=data.get("waiting_reason"),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if self.last_session:
            payload["last_session"] = self.last_session.to_dict()
        payload["artifact_contract"] = self.artifact_contract.to_dict()
        return payload


@dataclass(slots=True)
class TaskState:
    task_id: str
    title: str
    worktree_branch: str
    worktree_path: str
    status: str
    current_step_index: int
    source_docs: list[str]
    inputs: dict[str, Any]
    steps: list[StepState]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskState":
        return cls(
            task_id=str(data["task_id"]),
            title=str(data["title"]),
            worktree_branch=str(data["worktree_branch"]),
            worktree_path=str(data.get("worktree_path", "")),
            status=str(data["status"]),
            current_step_index=int(data.get("current_step_index", 0)),
            source_docs=[str(item) for item in data.get("source_docs", [])],
            inputs=dict(data.get("inputs", {})),
            steps=[StepState.from_dict(item) for item in data.get("steps", [])],
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["steps"] = [step.to_dict() for step in self.steps]
        return payload


@dataclass(slots=True)
class WorkflowState:
    run_id: str
    workspace: str
    status: str
    current_task_index: int
    tasks: list[TaskState]
    waiting_reason: str | None = None
    active_session_id: str | None = None
    manifest_path: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "WorkflowState":
        return cls(
            run_id=str(data["run_id"]),
            workspace=str(data["workspace"]),
            status=str(data["status"]),
            current_task_index=int(data.get("current_task_index", 0)),
            tasks=[TaskState.from_dict(item) for item in data.get("tasks", [])],
            waiting_reason=data.get("waiting_reason"),
            active_session_id=data.get("active_session_id"),
            manifest_path=data.get("manifest_path"),
            created_at=str(data.get("created_at", utc_now())),
            updated_at=str(data.get("updated_at", utc_now())),
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tasks"] = [task.to_dict() for task in self.tasks]
        return payload

    def touch(self) -> None:
        self.updated_at = utc_now()
