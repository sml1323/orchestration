from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_python_module_cli_help_executes() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root)

    result = subprocess.run(
        [sys.executable, "-m", "orch.cli", "--help"],
        cwd=repo_root,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "Live tmux-based multi-CLI orchestrator" in result.stdout
