from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import yaml

from .models import ArtifactContract, ProviderDefinition, RunManifest, StepDefinition, TaskDefinition


class ManifestError(ValueError):
    """Raised when the manifest is invalid."""


def _ensure_within_workspace(workspace: Path, candidate: Path, raw_path: str) -> Path:
    workspace_root = workspace.resolve()
    try:
        candidate.relative_to(workspace_root)
    except ValueError as exc:
        raise ManifestError(f"path {raw_path!r} resolves outside workspace") from exc
    return candidate


def _resolve_path(workspace: Path, base_dir: Path, raw_path: str) -> Path:
    raw = Path(raw_path)
    if raw.is_absolute():
        return _ensure_within_workspace(workspace, raw.resolve(), raw_path)

    workspace_candidate = _ensure_within_workspace(workspace, (workspace / raw).resolve(), raw_path)
    manifest_candidate = _ensure_within_workspace(workspace, (base_dir / raw).resolve(), raw_path)

    if workspace_candidate.exists():
        return workspace_candidate
    if manifest_candidate.exists():
        return manifest_candidate
    return workspace_candidate


def _load_mapping(path: Path) -> Mapping[str, Any]:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise ManifestError(f"failed to parse manifest {path}") from exc
    if not isinstance(data, Mapping):
        raise ManifestError("manifest root must be a mapping")
    return data


def _load_providers(raw: Mapping[str, Any]) -> dict[str, ProviderDefinition]:
    providers: dict[str, ProviderDefinition] = {}
    for name, config in raw.items():
        if not isinstance(config, Mapping):
            raise ManifestError(f"provider {name!r} must be a mapping")
        providers[name] = ProviderDefinition.from_dict(name, config)
    return providers


def load_manifest(path: str | Path) -> RunManifest:
    manifest_path = Path(path).resolve()
    base_dir = manifest_path.parent
    payload = _load_mapping(manifest_path)

    run_id = str(payload.get("runId", "")).strip()
    if not run_id:
        raise ManifestError("runId is required")

    workspace_raw = str(payload.get("workspace", "."))
    workspace = (base_dir / workspace_raw).resolve()
    if not workspace.exists():
        raise ManifestError(f"workspace does not exist: {workspace}")

    providers_raw = payload.get("providers", {})
    if not isinstance(providers_raw, Mapping) or not providers_raw:
        raise ManifestError("providers mapping is required")
    providers = _load_providers(providers_raw)

    verify_commands = [str(item) for item in payload.get("verifyCommands", [])]

    workflow_payload = payload.get("workflow", [])
    if not isinstance(workflow_payload, list) or not workflow_payload:
        raise ManifestError("workflow must be a non-empty list")

    workflow: list[StepDefinition] = []
    for item in workflow_payload:
        if not isinstance(item, Mapping):
            raise ManifestError("workflow entries must be mappings")
        step_id = str(item.get("id", "")).strip()
        kind = str(item.get("kind", "")).strip()
        provider = item.get("provider")
        prompt_file: Path | None = None
        if item.get("promptFile"):
            prompt_file = _resolve_path(workspace, base_dir, str(item["promptFile"]))
            if not prompt_file.exists():
                raise ManifestError(f"prompt file does not exist: {prompt_file}")
        contract_payload = item.get("artifactContract")
        if not isinstance(contract_payload, Mapping):
            raise ManifestError(f"artifactContract missing for workflow step {step_id!r}")
        commands = [str(command) for command in item.get("commands", [])]
        if kind == "command" and not commands:
            commands = verify_commands
        if not step_id or not kind:
            raise ManifestError("workflow entries require id and kind")
        if kind != "command" and not provider:
            raise ManifestError(f"workflow step {step_id!r} requires provider")
        workflow.append(
            StepDefinition(
                id=step_id,
                kind=kind,
                provider=str(provider) if provider else None,
                prompt_file=prompt_file,
                artifact_contract=ArtifactContract(
                    required_files=[str(value) for value in contract_payload.get("requiredFiles", [])],
                    request_input_file=str(contract_payload.get("requestInputFile", "request-input.json")),
                ),
                commands=commands,
            )
        )

    tasks_payload = payload.get("tasks", [])
    if not isinstance(tasks_payload, list) or not tasks_payload:
        raise ManifestError("tasks must be a non-empty list")

    tasks: list[TaskDefinition] = []
    for item in tasks_payload:
        if not isinstance(item, Mapping):
            raise ManifestError("tasks entries must be mappings")
        task_id = str(item.get("taskId", "")).strip()
        title = str(item.get("title", "")).strip()
        worktree_branch = str(item.get("worktreeBranch", "")).strip()
        if not task_id or not title or not worktree_branch:
            raise ManifestError("taskId, title, and worktreeBranch are required")
        source_docs = [
            _resolve_path(workspace, base_dir, str(path_value))
            for path_value in item.get("sourceDocs", [])
        ]
        tasks.append(
            TaskDefinition(
                task_id=task_id,
                title=title,
                source_docs=source_docs,
                worktree_branch=worktree_branch,
                inputs=dict(item.get("inputs", {})),
            )
        )

    return RunManifest(
        run_id=run_id,
        workspace=workspace,
        workflow=workflow,
        tasks=tasks,
        providers=providers,
        verify_commands=verify_commands,
        manifest_path=manifest_path,
    )
