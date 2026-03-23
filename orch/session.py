from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import Protocol

from .models import SessionRecord


class CommandRunner(Protocol):
    def __call__(self, args: list[str], **kwargs: object): ...


def _default_command_runner(args: list[str], **kwargs: object):
    return subprocess.run(args, **kwargs)


class TmuxSessionManager:
    def __init__(self, command_runner: CommandRunner | None = None) -> None:
        self._run = command_runner or _default_command_runner

    @staticmethod
    def _target(session_name: str) -> str:
        return f"{session_name}:^.0"

    def build_session_record(
        self,
        session_name: str,
        provider: str,
        command: list[str],
        working_dir: Path,
        log_file: Path,
    ) -> SessionRecord:
        return SessionRecord(
            session_id=session_name,
            tmux_session_name=session_name,
            provider=provider,
            command=command,
            working_dir=str(working_dir),
            log_file=str(log_file),
        )

    def create_session(
        self,
        session_name: str,
        working_dir: Path,
        command: list[str],
        log_file: Path,
    ) -> None:
        shell_command = shlex.join(command)
        self._run(
            [
                "tmux",
                "new-session",
                "-d",
                "-s",
                session_name,
                "-c",
                str(working_dir),
                "/bin/sh",
                "-lc",
                shell_command,
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self._run(
            ["tmux", "set-option", "-t", session_name, "remain-on-exit", "on"],
            check=False,
            capture_output=True,
            text=True,
        )
        self._run(
            [
                "tmux",
                "pipe-pane",
                "-o",
                "-t",
                self._target(session_name),
                f"cat >> {shlex.quote(str(log_file))}",
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def send_input(self, session_name: str, text: str) -> None:
        self._run(
            ["tmux", "send-keys", "-t", self._target(session_name), "-l", text],
            check=False,
            capture_output=True,
            text=True,
        )
        self._run(
            ["tmux", "send-keys", "-t", self._target(session_name), "Enter"],
            check=False,
            capture_output=True,
            text=True,
        )

    def capture_output(self, session_name: str, lines: int = 200) -> str:
        result = self._run(
            ["tmux", "capture-pane", "-t", self._target(session_name), "-p", "-e", "-S", f"-{lines}"],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.stdout if result.returncode == 0 else ""

    def session_exists(self, session_name: str) -> bool:
        result = self._run(
            ["tmux", "has-session", "-t", session_name],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def pane_dead(self, session_name: str) -> bool:
        result = self._run(
            ["tmux", "display-message", "-t", self._target(session_name), "-p", "#{pane_dead}"],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.returncode == 0 and result.stdout.strip() == "1"

    def stop(self, session_name: str) -> None:
        self._run(
            ["tmux", "kill-session", "-t", session_name],
            check=False,
            capture_output=True,
            text=True,
        )

    def attach(self, session_name: str) -> None:
        self._run(["tmux", "attach-session", "-t", session_name], check=False)
