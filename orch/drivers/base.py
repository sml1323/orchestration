from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from ..models import ProviderDefinition, SessionRecord, StepState
from ..session import TmuxSessionManager


@dataclass(slots=True)
class SessionObservation:
    state: str
    sentinel: str | None
    output: str


class StepDriver(ABC):
    SENTINEL_RE = re.compile(r"ORCH_STATUS:\s*(SUCCEEDED|FAILED|NEEDS_INPUT)")

    def __init__(self, waiting_patterns: Iterable[str], running_patterns: Iterable[str]) -> None:
        self.waiting_patterns = tuple(pattern.lower() for pattern in waiting_patterns)
        self.running_patterns = tuple(pattern.lower() for pattern in running_patterns)

    @abstractmethod
    def build_command(self, provider: ProviderDefinition | None, step: StepState) -> list[str]:
        raise NotImplementedError

    def start_step(
        self,
        session_manager: TmuxSessionManager,
        session_name: str,
        working_dir: Path,
        step: StepState,
        provider: ProviderDefinition | None,
        prompt_text: str,
        log_file: Path,
        sleep_fn,
    ) -> SessionRecord:
        session_manager.create_session(session_name, working_dir, self.build_command(provider, step), log_file)
        if provider is not None and provider.startup_delay > 0:
            sleep_fn(provider.startup_delay)
        if prompt_text:
            session_manager.send_input(session_name, prompt_text)
        return session_manager.build_session_record(
            session_name=session_name,
            provider=provider.name if provider else "command",
            command=self.build_command(provider, step),
            working_dir=working_dir,
            log_file=log_file,
        )

    def capture_status(self, session_manager: TmuxSessionManager, session_name: str) -> SessionObservation:
        output = session_manager.capture_output(session_name)
        return self.parse_output(output, pane_dead=session_manager.pane_dead(session_name))

    def send_input(self, session_manager: TmuxSessionManager, session_name: str, text: str) -> None:
        session_manager.send_input(session_name, text)

    def stop(self, session_manager: TmuxSessionManager, session_name: str) -> None:
        session_manager.stop(session_name)

    def parse_output(self, output: str, pane_dead: bool = False) -> SessionObservation:
        sentinel_match = self.SENTINEL_RE.search(output)
        if sentinel_match:
            sentinel = sentinel_match.group(1)
            state = "waiting_input" if sentinel == "NEEDS_INPUT" else "idle"
            return SessionObservation(state=state, sentinel=sentinel, output=output)

        lowered = output.lower()
        if any(pattern in lowered for pattern in self.waiting_patterns):
            return SessionObservation(state="waiting_input", sentinel=None, output=output)
        if any(pattern in lowered for pattern in self.running_patterns):
            return SessionObservation(state="running", sentinel=None, output=output)
        if pane_dead:
            return SessionObservation(state="idle", sentinel=None, output=output)
        return SessionObservation(state="running", sentinel=None, output=output)


class DriverFactory:
    def __init__(self) -> None:
        from .claude import ClaudeDriver
        from .codex import CodexDriver
        from .command import CommandDriver
        from .gemini import GeminiDriver

        self._providers = {
            "claude": ClaudeDriver,
            "codex": CodexDriver,
            "gemini": GeminiDriver,
            "__command__": CommandDriver,
        }

    def create(self, step: StepState) -> StepDriver:
        if step.kind == "command":
            return self._providers["__command__"]()
        if step.provider not in self._providers:
            raise KeyError(f"unsupported provider: {step.provider}")
        return self._providers[step.provider]()
