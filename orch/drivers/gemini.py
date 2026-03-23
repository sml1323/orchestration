from __future__ import annotations

from .base import StepDriver


class GeminiDriver(StepDriver):
    def __init__(self) -> None:
        super().__init__(
            waiting_patterns=("allow", "(y/n)", "[y/n]", "approve", "permission", "execute?"),
            running_patterns=("thinking", "working", "processing", "esc to interrupt", "ctrl+c to interrupt"),
        )

    def build_command(self, provider, step) -> list[str]:
        args = [provider.binary]
        args.extend(provider.args)
        return args
