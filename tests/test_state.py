from pathlib import Path

from orch.manifest import load_manifest
from orch.state import StateStore


def build_manifest(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workflow").mkdir()
    (workspace / "workflow" / "step.md").write_text("Do {task_title}\n")
    manifest_path = workspace / "manifest.yaml"
    manifest_path.write_text(
        """
runId: demo-run
workspace: .
providers:
  claude:
    binary: claude
workflow:
  - id: create-task
    kind: llm
    provider: claude
    promptFile: workflow/step.md
    artifactContract:
      requiredFiles:
        - task-plan.md
tasks:
  - taskId: task-1
    title: Demo task
    sourceDocs: []
    worktreeBranch: feat/task-1
    inputs: {}
""".strip()
    )
    return load_manifest(manifest_path)


def test_state_store_initializes_state_tree(tmp_path: Path) -> None:
    manifest = build_manifest(tmp_path)

    store = StateStore(manifest.workspace)
    state = store.initialize_run(manifest)

    assert state.run_id == "demo-run"
    assert (manifest.workspace / ".orch" / "workflow_state.json").exists()
    assert (manifest.workspace / ".orch" / "tasks" / "task-1.json").exists()
    assert (manifest.workspace / ".orch" / "events").exists()
    assert store.load_workflow_state().run_id == "demo-run"
