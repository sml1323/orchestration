from orch.drivers.claude import ClaudeDriver
from orch.drivers.codex import CodexDriver
from orch.drivers.gemini import GeminiDriver


def test_claude_driver_detects_waiting_and_sentinel() -> None:
    driver = ClaudeDriver()

    waiting = driver.parse_output("Allow execution? (y/n)\n")
    succeeded = driver.parse_output("done\nORCH_STATUS: SUCCEEDED\n")

    assert waiting.state == "waiting_input"
    assert succeeded.sentinel == "SUCCEEDED"


def test_codex_driver_detects_running_state() -> None:
    driver = CodexDriver()
    observation = driver.parse_output("thinking...\nesc to interrupt\n")

    assert observation.state == "running"
    assert observation.sentinel is None


def test_gemini_driver_detects_input_prompt() -> None:
    driver = GeminiDriver()
    observation = driver.parse_output("Need permission to execute? [y/n]\n")

    assert observation.state == "waiting_input"
