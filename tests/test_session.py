from pathlib import Path

from orch.session import TmuxSessionManager


class FakeCompletedProcess:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **_: object) -> FakeCompletedProcess:
        self.calls.append(args)
        if args[:3] == ["tmux", "capture-pane", "-t"]:
            return FakeCompletedProcess(stdout="captured\n")
        if args[:3] == ["tmux", "has-session", "-t"]:
            return FakeCompletedProcess(returncode=0)
        return FakeCompletedProcess()


def test_tmux_manager_builds_expected_commands(tmp_path: Path) -> None:
    runner = FakeRunner()
    manager = TmuxSessionManager(command_runner=runner)

    manager.create_session(
        session_name="orch_demo",
        working_dir=tmp_path,
        command=["claude"],
        log_file=tmp_path / "session.log",
    )
    manager.send_input("orch_demo", "hello")
    captured = manager.capture_output("orch_demo")

    assert captured == "captured\n"
    assert runner.calls[0][:5] == ["tmux", "new-session", "-d", "-s", "orch_demo"]
    assert ["tmux", "send-keys", "-t", "orch_demo:^.0", "-l", "hello"] in runner.calls
    assert ["tmux", "send-keys", "-t", "orch_demo:^.0", "Enter"] in runner.calls
