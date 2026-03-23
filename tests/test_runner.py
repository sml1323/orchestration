from pathlib import Path

from orch.manifest import load_manifest
from orch.runner import Orchestrator


class FakeDriver:
    def __init__(self, scripted_states: list[tuple[str, str | None]], artifact_name: str) -> None:
        self.scripted_states = scripted_states
        self.artifact_name = artifact_name
        self.capture_count = 0

    def start_step(self, session_manager, session_name, working_dir, step, provider, prompt_text, log_file, sleep_fn):
        artifact_dir = Path(step.artifact_dir)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        if self.scripted_states[-1][1] == "SUCCEEDED":
            (artifact_dir / self.artifact_name).write_text("ok\n")
        if self.scripted_states[-1][1] == "NEEDS_INPUT":
            (artifact_dir / "request-input.json").write_text('{"question":"Need input"}\n')
        session_manager.create_session(session_name, working_dir, ["fake"], log_file)
        session_manager.send_input(session_name, prompt_text)
        return session_manager.build_session_record(session_name, provider.name if provider else "fake", ["fake"], working_dir, log_file)

    def capture_status(self, session_manager, session_name):
        state, sentinel = self.scripted_states[min(self.capture_count, len(self.scripted_states) - 1)]
        self.capture_count += 1
        return type("Observation", (), {"state": state, "sentinel": sentinel, "output": f"ORCH_STATUS: {sentinel}" if sentinel else "running"})()

    def send_input(self, session_manager, session_name, text):
        session_manager.send_input(session_name, text)

    def stop(self, session_manager, session_name):
        session_manager.stop(session_name)


class FakeDriverFactory:
    def __init__(self) -> None:
        self.drivers = {
            "claude": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "task-plan.md"),
            "codex": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "implementation-summary.md"),
            "gemini": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "review.md"),
            "__command__": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "verify-result.json"),
        }

    def create(self, step):
        if step.kind == "command":
            return self.drivers["__command__"]
        return self.drivers[step.provider]


class FakeSessionManager:
    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, object]] = {}

    def create_session(self, session_name, working_dir, command, log_file):
        self.sessions[session_name] = {
            "working_dir": str(working_dir),
            "command": command,
            "log_file": str(log_file),
            "inputs": [],
            "artifact_dir": "",
        }

    def send_input(self, session_name, text):
        self.sessions[session_name]["inputs"].append(text)

    def build_session_record(self, session_name, provider, command, working_dir, log_file):
        return {
            "session_id": session_name,
            "tmux_session_name": session_name,
            "provider": provider,
            "command": command,
            "working_dir": str(working_dir),
            "log_file": str(log_file),
            "active": True,
        }

    def session_exists(self, session_name):
        return session_name in self.sessions

    def capture_output(self, session_name, lines=200):
        return ""

    def stop(self, session_name):
        self.sessions.pop(session_name, None)

    def pane_dead(self, session_name):
        return False

    def attach(self, session_name):
        raise AssertionError("attach not expected in tests")

    def assign_artifact_dir(self, session_name, artifact_dir):
        self.sessions[session_name]["artifact_dir"] = str(artifact_dir)


class FakeWorktreeManager:
    def __init__(self, root: Path) -> None:
        self.root = root

    def ensure_worktree(self, task):
        path = self.root / task.task_id
        path.mkdir(parents=True, exist_ok=True)
        return path


def write_manifest(tmp_path: Path) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workflow").mkdir()
    for name in ("create.md", "implement.md", "review.md"):
        (workspace / "workflow" / name).write_text(f"{name} {{task_title}}\n")
    manifest = workspace / "manifest.yaml"
    manifest.write_text(
        """
runId: demo-run
workspace: .
providers:
  claude:
    binary: claude
  codex:
    binary: codex
  gemini:
    binary: gemini
verifyCommands:
  - "echo verified > verify.txt"
workflow:
  - id: create-task
    kind: llm
    provider: claude
    promptFile: workflow/create.md
    artifactContract:
      requiredFiles: [task-plan.md]
  - id: implement
    kind: llm
    provider: codex
    promptFile: workflow/implement.md
    artifactContract:
      requiredFiles: [implementation-summary.md]
  - id: review
    kind: llm
    provider: gemini
    promptFile: workflow/review.md
    artifactContract:
      requiredFiles: [review.md]
  - id: verify
    kind: command
    artifactContract:
      requiredFiles: [verify-result.json]
tasks:
  - taskId: task-1
    title: Demo 1
    sourceDocs: []
    worktreeBranch: feat/task-1
    inputs: {}
  - taskId: task-2
    title: Demo 2
    sourceDocs: []
    worktreeBranch: feat/task-2
    inputs: {}
""".strip()
    )
    return manifest


def test_runner_processes_tasks_in_queue_order(tmp_path: Path) -> None:
    manifest = load_manifest(write_manifest(tmp_path))
    orchestrator = Orchestrator(
        session_manager=FakeSessionManager(),
        driver_factory=FakeDriverFactory(),
        worktree_manager=FakeWorktreeManager(tmp_path / "worktrees"),
        poll_interval=0.0,
        step_timeout_seconds=5.0,
        sleep_fn=lambda _: None,
    )

    state = orchestrator.run_manifest(manifest)

    assert state.status == "completed"
    assert [task.task_id for task in state.tasks] == ["task-1", "task-2"]
    assert all(task.status == "completed" for task in state.tasks)


class FakeWaitingDriver(FakeDriver):
    def __init__(self) -> None:
        super().__init__([("waiting_input", "NEEDS_INPUT"), ("idle", "SUCCEEDED")], "task-plan.md")
        self.answered = False

    def start_step(self, session_manager, session_name, working_dir, step, provider, prompt_text, log_file, sleep_fn):
        artifact_dir = Path(step.artifact_dir)
        artifact_dir.mkdir(parents=True, exist_ok=True)
        (artifact_dir / "request-input.json").write_text('{"question":"Need input"}\n')
        session_manager.create_session(session_name, working_dir, ["fake"], log_file)
        session_manager.assign_artifact_dir(session_name, artifact_dir)
        session_manager.send_input(session_name, prompt_text)
        return session_manager.build_session_record(session_name, provider.name if provider else "fake", ["fake"], working_dir, log_file)

    def capture_status(self, session_manager, session_name):
        if self.answered:
            artifact_dir = Path(session_manager.sessions[session_name]["artifact_dir"])
            (artifact_dir / self.artifact_name).write_text("ok\n")
            return type("Observation", (), {"state": "idle", "sentinel": "SUCCEEDED", "output": "ORCH_STATUS: SUCCEEDED"})()
        return type("Observation", (), {"state": "waiting_input", "sentinel": "NEEDS_INPUT", "output": "ORCH_STATUS: NEEDS_INPUT"})()

    def send_input(self, session_manager, session_name, text):
        self.answered = True
        super().send_input(session_manager, session_name, text)


class FakeWaitingDriverFactory:
    def __init__(self) -> None:
        self.waiting_driver = FakeWaitingDriver()
        self.normal_drivers = {
            "codex": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "implementation-summary.md"),
            "gemini": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "review.md"),
            "__command__": FakeDriver([("running", None), ("idle", "SUCCEEDED")], "verify-result.json"),
        }

    def create(self, step):
        if step.provider == "claude":
            return self.waiting_driver
        if step.kind == "command":
            return self.normal_drivers["__command__"]
        return self.normal_drivers[step.provider]


def test_runner_waits_for_input_and_resume_continues(tmp_path: Path) -> None:
    manifest = load_manifest(write_manifest(tmp_path))
    session_manager = FakeSessionManager()
    driver_factory = FakeWaitingDriverFactory()
    worktree_manager = FakeWorktreeManager(tmp_path / "worktrees")

    orchestrator = Orchestrator(
        session_manager=session_manager,
        driver_factory=driver_factory,
        worktree_manager=worktree_manager,
        poll_interval=0.0,
        step_timeout_seconds=5.0,
        sleep_fn=lambda _: None,
    )

    state = orchestrator.run_manifest(manifest)
    assert state.status == "waiting_input"

    waiting_task = state.tasks[0]
    waiting_step = waiting_task.steps[0]
    orchestrator.send_input(manifest.workspace, manifest.run_id, waiting_task.task_id, waiting_step.id, "continue")

    resumed_state = Orchestrator(
        session_manager=session_manager,
        driver_factory=driver_factory,
        worktree_manager=worktree_manager,
        poll_interval=0.0,
        step_timeout_seconds=5.0,
        sleep_fn=lambda _: None,
    ).resume(manifest.workspace, manifest.run_id)

    assert resumed_state.status == "completed"


def test_stop_marks_manual_stop_and_inactive_session(tmp_path: Path) -> None:
    manifest = load_manifest(write_manifest(tmp_path))
    session_manager = FakeSessionManager()
    driver_factory = FakeWaitingDriverFactory()
    worktree_manager = FakeWorktreeManager(tmp_path / "worktrees")

    orchestrator = Orchestrator(
        session_manager=session_manager,
        driver_factory=driver_factory,
        worktree_manager=worktree_manager,
        poll_interval=0.0,
        step_timeout_seconds=5.0,
        sleep_fn=lambda _: None,
    )

    state = orchestrator.run_manifest(manifest)
    assert state.status == "waiting_input"

    stopped_state = orchestrator.stop(manifest.workspace, manifest.run_id)
    stopped_step = stopped_state.tasks[0].steps[0]

    assert stopped_state.status == "waiting_input"
    assert stopped_state.waiting_reason == "manual_stop"
    assert stopped_step.waiting_reason == "manual_stop"
    assert stopped_step.last_session is not None
    assert stopped_step.last_session.active is False
    assert stopped_step.last_session.ended_at is not None
