from __future__ import annotations

import json
import shutil
from pathlib import Path

from .events import EventLogger
from .models import RunManifest, StepState, TaskState, WorkflowState


class StateStore:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.state_root = self.workspace / ".orch"
        self.workflow_path = self.state_root / "workflow_state.json"
        self.tasks_root = self.state_root / "tasks"
        self.artifacts_root = self.state_root / "artifacts"
        self.events_root = self.state_root / "events"
        self.locks_root = self.state_root / "locks"
        self.event_logger = EventLogger(self.events_root / "eventlog.jsonl")

    def reset(self) -> None:
        if self.state_root.exists():
            shutil.rmtree(self.state_root)

    def initialize_run(self, manifest: RunManifest) -> WorkflowState:
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.tasks_root.mkdir(parents=True, exist_ok=True)
        self.artifacts_root.mkdir(parents=True, exist_ok=True)
        self.events_root.mkdir(parents=True, exist_ok=True)
        self.locks_root.mkdir(parents=True, exist_ok=True)

        tasks: list[TaskState] = []
        for task in manifest.tasks:
            step_states: list[StepState] = []
            for step in manifest.workflow:
                artifact_dir = self.artifacts_root / task.task_id / step.id
                artifact_dir.mkdir(parents=True, exist_ok=True)
                step_states.append(
                    StepState(
                        id=step.id,
                        kind=step.kind,
                        provider=step.provider,
                        status="pending",
                        prompt_file=str(step.prompt_file) if step.prompt_file else None,
                        artifact_dir=str(artifact_dir),
                        artifact_contract=step.artifact_contract,
                        commands=list(step.commands),
                    )
                )
            tasks.append(
                TaskState(
                    task_id=task.task_id,
                    title=task.title,
                    worktree_branch=task.worktree_branch,
                    worktree_path="",
                    status="queued",
                    current_step_index=0,
                    source_docs=[str(path) for path in task.source_docs],
                    inputs=dict(task.inputs),
                    steps=step_states,
                )
            )

        state = WorkflowState(
            run_id=manifest.run_id,
            workspace=str(manifest.workspace),
            status="pending",
            current_task_index=0,
            tasks=tasks,
            manifest_path=str(manifest.manifest_path) if manifest.manifest_path else None,
        )
        self.save_workflow_state(state)
        return state

    def save_workflow_state(self, state: WorkflowState) -> None:
        state.touch()
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.workflow_path.write_text(json.dumps(state.to_dict(), indent=2, ensure_ascii=True) + "\n")
        self.tasks_root.mkdir(parents=True, exist_ok=True)
        for task in state.tasks:
            task_path = self.tasks_root / f"{task.task_id}.json"
            task_path.write_text(json.dumps(task.to_dict(), indent=2, ensure_ascii=True) + "\n")

    def load_workflow_state(self) -> WorkflowState:
        payload = json.loads(self.workflow_path.read_text())
        return WorkflowState.from_dict(payload)
