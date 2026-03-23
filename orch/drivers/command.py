from __future__ import annotations

import shlex
from pathlib import Path

from .base import StepDriver


class CommandDriver(StepDriver):
    def __init__(self) -> None:
        super().__init__(waiting_patterns=(), running_patterns=())

    def build_command(self, provider, step) -> list[str]:
        required_artifacts = [Path(step.artifact_dir) / name for name in step.artifact_contract.required_files]
        result_file = required_artifacts[0] if required_artifacts else Path(step.artifact_dir) / "result.json"
        command_block = "\n".join(step.commands) if step.commands else "true"
        script = "\n".join(
            [
                "set +e",
                f"mkdir -p {shlex.quote(str(result_file.parent))}",
                command_block,
                "exit_code=$?",
                f"printf '{{\\n  \"exit_code\": %s\\n}}\\n' \"$exit_code\" > {shlex.quote(str(result_file))}",
                'if [ "$exit_code" -eq 0 ]; then',
                '  echo "ORCH_STATUS: SUCCEEDED"',
                "else",
                '  echo "ORCH_STATUS: FAILED"',
                "fi",
                'exit "$exit_code"',
            ]
        )
        return ["/bin/bash", "-lc", script]
