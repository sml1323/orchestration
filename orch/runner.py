from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from .drivers import DriverFactory
from .lock import FileLock
from .manifest import RunManifest, load_manifest
from .models import ProviderDefinition, SessionRecord, StepState, TaskState, WorkflowState, utc_now
from .prompting import PromptRenderer
from .session import TmuxSessionManager
from .state import StateStore
from .worktree import WorktreeManager


_TOKEN_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _sanitize_token(value: str, max_length: int = 24) -> str:
    safe = _TOKEN_RE.sub("-", value).strip("-")
    return safe[:max_length] or "step"


class Orchestrator:
    def __init__(
        self,
        session_manager: TmuxSessionManager | None = None,
        driver_factory: DriverFactory | None = None,
        worktree_manager: WorktreeManager | None = None,
        prompt_renderer: PromptRenderer | None = None,
        poll_interval: float = 1.0,
        step_timeout_seconds: float = 300.0,
        sleep_fn=time.sleep,
        clock_fn=time.monotonic,
    ) -> None:
        self.session_manager = session_manager or TmuxSessionManager()
        self.driver_factory = driver_factory or DriverFactory()
        self.worktree_manager = worktree_manager
        self.prompt_renderer = prompt_renderer or PromptRenderer()
        self.poll_interval = poll_interval
        self.step_timeout_seconds = step_timeout_seconds
        self.sleep_fn = sleep_fn
        self.clock_fn = clock_fn

    def run(self, manifest_path: str | Path) -> WorkflowState:
        return self.run_manifest(load_manifest(manifest_path))

    def run_manifest(self, manifest: RunManifest) -> WorkflowState:
        store = StateStore(manifest.workspace)
        worktree_manager = self.worktree_manager or WorktreeManager(manifest.workspace)
        with FileLock(store.locks_root / "workflow.lock"):
            store.reset()
            state = store.initialize_run(manifest)
            store.event_logger.append("run_initialized", run_id=state.run_id)
            return self._process_run(state, manifest, store, worktree_manager)

    def resume(self, workspace: str | Path, run_id: str | None = None) -> WorkflowState:
        store = StateStore(Path(workspace))
        manifest_path = None
        with FileLock(store.locks_root / "workflow.lock"):
            state = store.load_workflow_state()
            if run_id and state.run_id != run_id:
                raise ValueError(f"active run {state.run_id!r} does not match {run_id!r}")
            manifest_path = state.manifest_path
            if not manifest_path:
                raise ValueError("manifest path missing from workflow_state.json")
            manifest = load_manifest(manifest_path)
            worktree_manager = self.worktree_manager or WorktreeManager(manifest.workspace)
            return self._process_run(state, manifest, store, worktree_manager)

    def send_input(
        self,
        workspace: str | Path,
        run_id: str,
        task_id: str,
        step_id: str,
        text: str,
    ) -> WorkflowState:
        store = StateStore(Path(workspace))
        with FileLock(store.locks_root / "workflow.lock"):
            state = store.load_workflow_state()
            if state.run_id != run_id:
                raise ValueError(f"active run {state.run_id!r} does not match {run_id!r}")
            task = self._find_task(state, task_id)
            step = self._find_step(task, step_id)
            if step.status != "waiting_input" or not step.last_session:
                raise ValueError("step is not waiting for input")
            driver = self.driver_factory.create(step)
            driver.send_input(self.session_manager, step.last_session.tmux_session_name, text)
            step.status = "running"
            step.waiting_reason = None
            task.status = "running_step"
            state.status = "running"
            state.waiting_reason = None
            store.event_logger.append("input_sent", run_id=state.run_id, task_id=task_id, step_id=step_id)
            store.save_workflow_state(state)
            return state

    def stop(self, workspace: str | Path, run_id: str | None = None) -> WorkflowState:
        store = StateStore(Path(workspace))
        with FileLock(store.locks_root / "workflow.lock"):
            state = store.load_workflow_state()
            if run_id and state.run_id != run_id:
                raise ValueError(f"active run {state.run_id!r} does not match {run_id!r}")
            if state.current_task_index >= len(state.tasks):
                return state
            task = state.tasks[state.current_task_index]
            step = task.steps[task.current_step_index]
            if step.last_session:
                self.session_manager.stop(step.last_session.tmux_session_name)
                self._mark_session_stopped(step)
            step.status = "waiting_input"
            step.waiting_reason = "manual_stop"
            task.status = "blocked"
            state.status = "waiting_input"
            state.waiting_reason = "manual_stop"
            state.active_session_id = None
            store.event_logger.append("run_stopped", run_id=state.run_id, task_id=task.task_id, step_id=step.id)
            store.save_workflow_state(state)
            return state

    def attach(self, workspace: str | Path, identifier: str) -> None:
        store = StateStore(Path(workspace))
        state = store.load_workflow_state()
        session_name = identifier
        for task in state.tasks:
            if task.task_id == identifier:
                if task.current_step_index >= len(task.steps):
                    raise ValueError("task has no active session")
                step = task.steps[task.current_step_index]
                if not step.last_session:
                    raise ValueError("task has no active session")
                session_name = step.last_session.tmux_session_name
                break
        self.session_manager.attach(session_name)

    def _process_run(
        self,
        state: WorkflowState,
        manifest: RunManifest,
        store: StateStore,
        worktree_manager: WorktreeManager,
    ) -> WorkflowState:
        for task_index in range(state.current_task_index, len(state.tasks)):
            task = state.tasks[task_index]
            state.current_task_index = task_index
            if task.status == "completed":
                continue
            if not task.worktree_path:
                task.worktree_path = str(worktree_manager.ensure_worktree(task))
            task.status = "running_step"
            store.event_logger.append("task_started", run_id=state.run_id, task_id=task.task_id)
            for step_index in range(task.current_step_index, len(task.steps)):
                task.current_step_index = step_index
                step = task.steps[step_index]
                if step.status == "succeeded":
                    continue
                provider = manifest.providers.get(step.provider) if step.provider else None
                driver = self.driver_factory.create(step)
                if step.status != "waiting_input" or not step.last_session or not self.session_manager.session_exists(step.last_session.tmux_session_name):
                    self._start_step(state, task, step, driver, provider, store)
                state.status = "running"
                task.status = "running_step"
                store.save_workflow_state(state)
                outcome = self._poll_step(state, task, step, driver, store)
                if outcome == "waiting_input":
                    return store.load_workflow_state()
                if outcome == "failed":
                    return store.load_workflow_state()
                task.current_step_index = step_index + 1
            task.status = "completed"
            store.event_logger.append("task_completed", run_id=state.run_id, task_id=task.task_id)
            store.save_workflow_state(state)
        state.status = "completed"
        state.active_session_id = None
        store.event_logger.append("run_completed", run_id=state.run_id)
        store.save_workflow_state(state)
        return state

    def _start_step(
        self,
        state: WorkflowState,
        task: TaskState,
        step: StepState,
        driver,
        provider: ProviderDefinition | None,
        store: StateStore,
    ) -> None:
        artifact_dir = Path(step.artifact_dir)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        previous_artifacts = self._collect_previous_artifacts(task, upto_step=step.id)
        required_artifacts = [str(artifact_dir / name) for name in step.artifact_contract.required_files]
        step.commands = self.prompt_renderer.render_commands(
            commands=step.commands,
            task_id=task.task_id,
            task_title=task.title,
            task_inputs=task.inputs,
            source_docs=task.source_docs,
            previous_artifacts=previous_artifacts,
            required_artifacts=required_artifacts,
            request_input_file=str(artifact_dir / step.artifact_contract.request_input_file),
        )
        prompt_text = ""
        if step.prompt_file:
            prompt_text = self.prompt_renderer.render(
                template_path=Path(step.prompt_file),
                task_id=task.task_id,
                task_title=task.title,
                task_inputs=task.inputs,
                source_docs=task.source_docs,
                previous_artifacts=previous_artifacts,
                required_artifacts=required_artifacts,
                request_input_file=str(artifact_dir / step.artifact_contract.request_input_file),
                verify_commands=step.commands,
            )
            rendered_prompt_file = artifact_dir / "rendered-prompt.md"
            rendered_prompt_file.write_text(prompt_text)
            step.rendered_prompt_file = str(rendered_prompt_file)

        session_name = self._session_name(state.run_id, task.task_id, step.id)
        log_file = artifact_dir / "session.log"
        session_record = driver.start_step(
            self.session_manager,
            session_name,
            Path(task.worktree_path),
            step,
            provider,
            prompt_text,
            log_file,
            self.sleep_fn,
        )
        step.last_session = SessionRecord.coerce(session_record)
        step.status = "running"
        step.waiting_reason = None
        step.started_at = step.started_at or step.last_session.started_at
        state.active_session_id = step.last_session.session_id
        store.event_logger.append("step_started", run_id=state.run_id, task_id=task.task_id, step_id=step.id, session=step.last_session.tmux_session_name)
        store.save_workflow_state(state)

    def _poll_step(self, state: WorkflowState, task: TaskState, step: StepState, driver, store: StateStore) -> str:
        started = self.clock_fn()
        assert step.last_session is not None
        session_name = step.last_session.tmux_session_name
        while True:
            observation = driver.capture_status(self.session_manager, session_name)
            snapshot_path = Path(step.artifact_dir) / "last-output.txt"
            snapshot_path.write_text(observation.output)
            step.last_session.last_snapshot_file = str(snapshot_path)
            if observation.sentinel == "SUCCEEDED":
                if not self._validate_required_artifacts(step):
                    observation = type("Observation", (), {"sentinel": "FAILED", "state": "idle", "output": observation.output})()
                else:
                    step.status = "succeeded"
                    self.session_manager.stop(session_name)
                    self._mark_session_stopped(step)
                    step.finished_at = utc_now()
                    state.active_session_id = None
                    store.event_logger.append("step_succeeded", run_id=state.run_id, task_id=task.task_id, step_id=step.id)
                    store.save_workflow_state(state)
                    return "succeeded"
            if observation.sentinel == "FAILED":
                step.status = "failed"
                step.finished_at = utc_now()
                task.status = "failed"
                state.status = "failed"
                state.waiting_reason = "step_failed"
                self.session_manager.stop(session_name)
                self._mark_session_stopped(step)
                state.active_session_id = None
                store.event_logger.append("step_failed", run_id=state.run_id, task_id=task.task_id, step_id=step.id)
                store.save_workflow_state(state)
                return "failed"
            if observation.sentinel == "NEEDS_INPUT" or observation.state == "waiting_input":
                request_input_file = Path(step.artifact_dir) / step.artifact_contract.request_input_file
                if observation.sentinel == "NEEDS_INPUT" and not request_input_file.exists():
                    request_input_file.write_text(json.dumps({"question": "Input required"}, indent=2) + "\n")
                step.status = "waiting_input"
                step.waiting_reason = "provider_waiting"
                task.status = "blocked"
                state.status = "waiting_input"
                state.waiting_reason = "provider_waiting"
                store.event_logger.append("step_waiting_input", run_id=state.run_id, task_id=task.task_id, step_id=step.id)
                store.save_workflow_state(state)
                return "waiting_input"
            if self.clock_fn() - started > self.step_timeout_seconds:
                step.status = "timed_out"
                step.finished_at = utc_now()
                task.status = "failed"
                state.status = "failed"
                state.waiting_reason = "timeout"
                self.session_manager.stop(session_name)
                self._mark_session_stopped(step)
                state.active_session_id = None
                store.event_logger.append("step_timed_out", run_id=state.run_id, task_id=task.task_id, step_id=step.id)
                store.save_workflow_state(state)
                return "failed"
            self.sleep_fn(self.poll_interval)

    @staticmethod
    def _mark_session_stopped(step: StepState) -> None:
        if not step.last_session:
            return
        step.last_session.active = False
        step.last_session.ended_at = utc_now()

    @staticmethod
    def _collect_previous_artifacts(task: TaskState, upto_step: str) -> list[str]:
        artifacts: list[str] = []
        for step in task.steps:
            if step.id == upto_step:
                break
            for required in step.artifact_contract.required_files:
                path = Path(step.artifact_dir) / required
                if path.exists():
                    artifacts.append(str(path))
        return artifacts

    @staticmethod
    def _validate_required_artifacts(step: StepState) -> bool:
        return all((Path(step.artifact_dir) / artifact).exists() for artifact in step.artifact_contract.required_files)

    @staticmethod
    def _find_task(state: WorkflowState, task_id: str) -> TaskState:
        for task in state.tasks:
            if task.task_id == task_id:
                return task
        raise ValueError(f"unknown task: {task_id}")

    @staticmethod
    def _find_step(task: TaskState, step_id: str) -> StepState:
        for step in task.steps:
            if step.id == step_id:
                return step
        raise ValueError(f"unknown step: {step_id}")

    @staticmethod
    def _session_name(run_id: str, task_id: str, step_id: str) -> str:
        token = uuid4().hex[:8]
        return "orch_" + "_".join(
            (
                _sanitize_token(run_id, 10),
                _sanitize_token(task_id, 10),
                _sanitize_token(step_id, 10),
                token,
            )
        )
