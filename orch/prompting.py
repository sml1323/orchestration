from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class PromptRenderer:
    """Renders prompt templates and appends orchestration contract instructions."""

    @staticmethod
    def _build_context(
        task_id: str,
        task_title: str,
        task_inputs: dict[str, Any],
        source_docs: list[str],
        previous_artifacts: list[str],
        required_artifacts: list[str],
        request_input_file: str,
        verify_commands: list[str],
    ) -> _SafeDict:
        context = _SafeDict(
            task_id=task_id,
            task_title=task_title,
            source_docs="\n".join(f"- {path}" for path in source_docs) or "- none",
            previous_artifacts="\n".join(f"- {path}" for path in previous_artifacts) or "- none",
            required_artifacts="\n".join(f"- {path}" for path in required_artifacts),
            request_input_file=request_input_file,
            verify_commands="\n".join(f"- {command}" for command in verify_commands) or "- none",
            task_inputs_json=json.dumps(task_inputs, indent=2, ensure_ascii=True),
        )
        for key, value in task_inputs.items():
            context[key] = value
        return context

    def render(
        self,
        template_path: Path,
        task_id: str,
        task_title: str,
        task_inputs: dict[str, Any],
        source_docs: list[str],
        previous_artifacts: list[str],
        required_artifacts: list[str],
        request_input_file: str,
        verify_commands: list[str],
    ) -> str:
        context = self._build_context(
            task_id=task_id,
            task_title=task_title,
            task_inputs=task_inputs,
            source_docs=source_docs,
            previous_artifacts=previous_artifacts,
            required_artifacts=required_artifacts,
            request_input_file=request_input_file,
            verify_commands=verify_commands,
        )

        rendered = template_path.read_text().format_map(context)
        contract = f"""

## Orchestrator Contract

- Write every required artifact exactly at these absolute/relative paths:
{context["required_artifacts"]}
- If you need user input, write JSON to `{request_input_file}` with keys `question` and optional `details`.
- If you complete successfully, print exactly: `ORCH_STATUS: SUCCEEDED`
- If you fail and cannot proceed, print exactly: `ORCH_STATUS: FAILED`
- If you need user input, print exactly: `ORCH_STATUS: NEEDS_INPUT`
- Do not omit the sentinel line.
- Do not ask follow-up questions in free text without also writing `{request_input_file}`.
"""
        return rendered.rstrip() + "\n" + contract

    def render_commands(
        self,
        commands: list[str],
        task_id: str,
        task_title: str,
        task_inputs: dict[str, Any],
        source_docs: list[str],
        previous_artifacts: list[str],
        required_artifacts: list[str],
        request_input_file: str,
    ) -> list[str]:
        context = self._build_context(
            task_id=task_id,
            task_title=task_title,
            task_inputs=task_inputs,
            source_docs=source_docs,
            previous_artifacts=previous_artifacts,
            required_artifacts=required_artifacts,
            request_input_file=request_input_file,
            verify_commands=commands,
        )
        return [command.format_map(context) for command in commands]
