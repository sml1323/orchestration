from __future__ import annotations

from .base import StepDriver


class ClaudeDriver(StepDriver):
    def __init__(self) -> None:
        super().__init__(
            waiting_patterns=("allow", "(y/n)", "[y/n]", "permission", "approve"),
            running_patterns=("esc to interrupt", "ctrl+c to interrupt", "thinking", "working", "processing"),
        )

    def build_command(self, provider, step) -> list[str]:
        args = [provider.binary]
        args.extend(provider.args)
        return args
