from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .models import TaskState


_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


class WorktreeError(RuntimeError):
    """Raised when a worktree cannot be created."""


class WorktreeManager:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.base_dir = self.workspace.parent / f"{self.workspace.name}-orch-worktrees"

    def ensure_worktree(self, task: TaskState) -> Path:
        if task.worktree_path:
            return Path(task.worktree_path)
        if not _SAFE_BRANCH_RE.match(task.worktree_branch):
            raise WorktreeError(f"invalid worktree branch: {task.worktree_branch}")
        self.base_dir.mkdir(parents=True, exist_ok=True)
        path = self.base_dir / task.task_id
        if path.exists():
            return path
        head_result = subprocess.run(
            ["git", "-C", str(self.workspace), "rev-parse", "--verify", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
        )
        if head_result.returncode != 0:
            raise WorktreeError("workspace must have at least one commit before creating worktrees")
        branch_result = subprocess.run(
            ["git", "-C", str(self.workspace), "show-ref", "--verify", f"refs/heads/{task.worktree_branch}"],
            check=False,
            capture_output=True,
            text=True,
        )
        command = ["git", "-C", str(self.workspace), "worktree", "add", str(path)]
        if branch_result.returncode == 0:
            command.append(task.worktree_branch)
        else:
            command.extend(["-b", task.worktree_branch, "HEAD"])
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if result.returncode != 0:
            raise WorktreeError(result.stderr.strip() or "failed to create worktree")
        return path
