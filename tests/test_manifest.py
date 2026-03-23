from pathlib import Path

import pytest

from orch.manifest import ManifestError, load_manifest
from orch.prompting import PromptRenderer


def test_load_manifest_resolves_workspace_and_steps(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workflow").mkdir()
    (workspace / "workflow" / "create-task.md").write_text("Create {task_title}\n")

    manifest_path = workspace / "demo.yaml"
    manifest_path.write_text(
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
  - "test -f {output_file}"
workflow:
  - id: create-task
    kind: llm
    provider: claude
    promptFile: workflow/create-task.md
    artifactContract:
      requiredFiles:
        - task-plan.md
tasks:
  - taskId: task-1
    title: Demo task
    sourceDocs:
      - README.md
    worktreeBranch: feat/task-1
    inputs:
      output_file: demo-output.md
""".strip()
    )

    manifest = load_manifest(manifest_path)

    assert manifest.run_id == "demo-run"
    assert manifest.workspace == workspace.resolve()
    assert manifest.workflow[0].artifact_contract.required_files == ["task-plan.md"]
    assert manifest.workflow[0].prompt_file == (workspace / "workflow" / "create-task.md").resolve()
    assert manifest.tasks[0].inputs["output_file"] == "demo-output.md"


def test_load_manifest_rejects_prompt_file_outside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    outside = tmp_path / "outside.md"
    outside.write_text("outside\n")

    manifest_path = workspace / "demo.yaml"
    manifest_path.write_text(
        f"""
runId: demo-run
workspace: .
providers:
  claude: {{}}
workflow:
  - id: create-task
    kind: llm
    provider: claude
    promptFile: ../{outside.name}
    artifactContract:
      requiredFiles:
        - task-plan.md
tasks:
  - taskId: task-1
    title: Demo task
    sourceDocs: []
    worktreeBranch: feat/task-1
    inputs: {{}}
""".strip()
    )

    with pytest.raises(ManifestError):
        load_manifest(manifest_path)


def test_load_manifest_prefers_workspace_relative_paths_for_nested_manifest(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workflow").mkdir()
    (workspace / "workflow" / "create-task.md").write_text("Create {task_title}\n")
    (workspace / "README.md").write_text("demo\n")
    manifest_dir = workspace / "examples"
    manifest_dir.mkdir()

    manifest_path = manifest_dir / "demo.yaml"
    manifest_path.write_text(
        """
runId: demo-run
workspace: ..
providers:
  codex:
    binary: codex
workflow:
  - id: create-task
    kind: llm
    provider: codex
    promptFile: workflow/create-task.md
    artifactContract:
      requiredFiles:
        - task-plan.md
tasks:
  - taskId: task-1
    title: Demo task
    sourceDocs:
      - README.md
    worktreeBranch: feat/task-1
    inputs: {}
""".strip()
    )

    manifest = load_manifest(manifest_path)

    assert manifest.workspace == workspace.resolve()
    assert manifest.workflow[0].prompt_file == (workspace / "workflow" / "create-task.md").resolve()
    assert manifest.tasks[0].source_docs == [(workspace / "README.md").resolve()]


def test_prompt_renderer_appends_contract(tmp_path: Path) -> None:
    prompt_file = tmp_path / "step.md"
    prompt_file.write_text("Implement {task_title}\n")

    renderer = PromptRenderer()
    prompt = renderer.render(
        template_path=prompt_file,
        task_id="task-1",
        task_title="Demo task",
        task_inputs={"output_file": "demo.md"},
        source_docs=["README.md"],
        previous_artifacts=[".orch/artifacts/task-1/create-task/task-plan.md"],
        required_artifacts=[str(tmp_path / "task-plan.md")],
        request_input_file=str(tmp_path / "request-input.json"),
        verify_commands=["test -f demo.md"],
    )

    assert "Implement Demo task" in prompt
    assert "ORCH_STATUS: SUCCEEDED" in prompt
    assert str(tmp_path / "request-input.json") in prompt


def test_prompt_renderer_renders_verify_commands_with_task_inputs() -> None:
    renderer = PromptRenderer()

    commands = renderer.render_commands(
        commands=["test -f {output_file}", "grep -q 'Demo output' {output_file}"],
        task_id="task-1",
        task_title="Demo task",
        task_inputs={"output_file": "examples/demo-target/output/task-1.md"},
        source_docs=[],
        previous_artifacts=[],
        required_artifacts=[],
        request_input_file="request-input.json",
    )

    assert commands == [
        "test -f examples/demo-target/output/task-1.md",
        "grep -q 'Demo output' examples/demo-target/output/task-1.md",
    ]
