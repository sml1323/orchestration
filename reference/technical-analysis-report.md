# Orchestration Runtime — 기술 분석 리포트

> 작성일: 2026-03-22  
> 입력 소스: `reference/` 문서 3건 + `agent-of-empires` 소스코드 + `product-brief`

---

## 1. 레퍼런스 소스 요약

### 1.1 메인 레퍼런스 (아키텍처 뼈대)

| 소스 | 핵심 기여 |
|------|----------|
| **ForgeFlow** (`Kingson4Wu/ForgeFlow`) | CLIAdapter + TmuxCtl + Rule System + 폴링 루프 — PTY 대화형 제어의 핵심 패턴 |
| **oh-my-opencode** | `boulder.json` 상태 머신, Planning/Execution 분리, Task JSON 원장 |
| **oh-my-codex** | 팀 파이프라인, `.omx/state/` 재개, Ralph 지속 루프 |
| **GSD 2** | Milestone→Slice→Task 계층, verification ladder, per-phase model selection |
| **deep-research-report.md** | Codex/Claude/Gemini CLI의 headless/JSON 출력 공식 인터페이스 정리 |

### 1.2 보조 레퍼런스 (구현 디테일)

| 소스 | 핵심 기여 |
|------|----------|
| **agent-of-empires** | CLI별 상태 감지 패턴, tmux 세션 래퍼, 에이전트 정의 구조 |
| **pexpect-mcp** | tmux 없이 순수 pexpect로 PTY 제어하는 대안 패턴 |
| **oh-my-openagent** | sub-agent별 tmux pane 자동 spawn + 실시간 모니터링 |

---

## 2. AoE에서 추출한 구현 패턴

### 2.1 CLI별 상태 감지 패턴 (→ Python CLIAdapter로 포팅)

AoE의 [status_detection.rs](file:///Users/imseungmin/work/orchestration/agent-of-empires/src/tmux/status_detection.rs)에서 각 AI CLI의 상태를 tmux pane 출력에서 감지하는 패턴을 정리했다.

#### 공통 패턴

```python
# 모든 CLI에서 공통으로 사용하는 spinner 문자
SPINNER_CHARS = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

# Running 상태 공통 키워드
RUNNING_KEYWORDS = ["esc to interrupt", "ctrl+c to interrupt"]

# Waiting 상태 공통 키워드 (승인 프롬프트)
APPROVAL_KEYWORDS = ["(y/n)", "[y/n]", "continue?", "proceed?", "approve", "allow"]

# 입력 대기 프롬프트 (마지막 10줄에서 탐색)
INPUT_PROMPTS = [">", "> ", ">>"]
```

#### CLI별 차이점

| CLI | Running 추가 | Waiting 추가 | 프롬프트 | 비고 |
|-----|-------------|-------------|---------|------|
| **Claude** | hook 기반 (pane 파싱 안함) | hook 기반 | — | `PreToolUse`→running, `Notification`(`permission_prompt`)→waiting, `Stop`→idle |
| **Codex** | `working`, `thinking` | `execute?`, `run command?` | `codex>`, `>` | pane 파싱 기반 |
| **Gemini** | spinner만 | `execute?` | `>` | hook 기반 가능: `BeforeTool`→running, `Notification`(`ToolPermission`)→waiting |
| **Copilot** | `Thinking`, `working` | `allow this tool`, `approve for the rest` | `copilot>`, `>` | pane 파싱 기반 |
| **OpenCode** | `esc to interrupt` | `enter to select`, `esc to cancel` | `>`, `>>`, `❯ 1./2./3.` | pane 파싱 기반 |
| **Vibe** | `running`, `reading`, `writing`, `executing`, `processing`, `generating`, `thinking`, `…`, `...` | `↑↓ navigate`, `⚠ ... command`, `yes and always allow` | `›` | Textual TUI라 세로 텍스트 조합 필요 |
| **Pi** | `thinking`, `working`, `reading`, `writing`, `executing` | — | `pi>`, `>` | 항상 auto-approve (승인 게이트 없음) |

#### Python 포팅 예시

```python
from abc import ABC, abstractmethod
from enum import Enum
import re

class AgentStatus(Enum):
    RUNNING = "running"
    WAITING = "waiting"  # 입력 대기 (프롬프트 또는 승인)
    IDLE = "idle"

class CLIAdapter(ABC):
    """ForgeFlow CLIAdapter + AoE status_detection 통합"""

    @abstractmethod
    def detect_status(self, content: str) -> AgentStatus:
        """tmux capture-pane 출력에서 상태 감지"""
        ...

    @abstractmethod
    def is_input_prompt(self, content: str) -> bool:
        """명령 입력 가능 상태인지 (= 이전 작업 완료)"""
        ...

class ClaudeAdapter(CLIAdapter):
    """Claude Code: hook 기반 우선, pane 파싱 fallback"""

    def detect_status(self, content: str) -> AgentStatus:
        # Claude는 hook 기반이 우선 → hook 파일 확인
        # fallback: pane 파싱 (AoE에서는 stub으로 Idle 반환)
        return AgentStatus.IDLE

class CodexAdapter(CLIAdapter):
    """Codex CLI: pane 파싱 기반"""

    RUNNING_PATTERNS = ["esc to interrupt", "ctrl+c to interrupt",
                        "working", "thinking"]
    APPROVAL_PATTERNS = ["approve", "allow", "(y/n)", "[y/n]",
                         "continue?", "proceed?", "execute?", "run command?"]

    def detect_status(self, content: str) -> AgentStatus:
        last_lines = "\n".join(content.strip().split("\n")[-30:]).lower()

        # Running 체크
        for pattern in self.RUNNING_PATTERNS:
            if pattern in last_lines:
                return AgentStatus.RUNNING
        for line in content.split("\n"):
            if any(s in line for s in SPINNER_CHARS):
                return AgentStatus.RUNNING

        # Waiting 체크 (승인)
        for pattern in self.APPROVAL_PATTERNS:
            if pattern in last_lines:
                return AgentStatus.WAITING

        # Waiting 체크 (입력 프롬프트)
        if self.is_input_prompt(content):
            return AgentStatus.WAITING

        return AgentStatus.IDLE

    def is_input_prompt(self, content: str) -> bool:
        non_empty = [l for l in content.strip().split("\n") if l.strip()]
        for line in non_empty[-10:]:
            clean = strip_ansi(line).strip()
            if clean in (">", "> ", "codex>"):
                return True
            if (clean.startswith("> ") and "esc" not in clean.lower()
                    and len(clean) < 100):
                return True
        return False

class GeminiAdapter(CLIAdapter):
    """Gemini CLI: pane 파싱 + hook 하이브리드"""

    def detect_status(self, content: str) -> AgentStatus:
        last_lines = "\n".join(content.strip().split("\n")[-30:]).lower()

        for kw in ["esc to interrupt", "ctrl+c to interrupt"]:
            if kw in last_lines:
                return AgentStatus.RUNNING
        for line in content.split("\n"):
            if any(s in line for s in SPINNER_CHARS):
                return AgentStatus.RUNNING

        for kw in ["(y/n)", "[y/n]", "allow", "approve",
                    "execute?", "enter to select", "esc to cancel"]:
            if kw in last_lines:
                return AgentStatus.WAITING

        if self.is_input_prompt(content):
            return AgentStatus.WAITING

        return AgentStatus.IDLE

    def is_input_prompt(self, content: str) -> bool:
        non_empty = [l for l in content.strip().split("\n") if l.strip()]
        for line in non_empty[-10:]:
            clean = strip_ansi(line).strip()
            if clean in (">", "> "):
                return True
        return False
```

### 2.2 tmux 세션 관리 패턴 (→ Python TmuxCtl로 포팅)

AoE의 [session.rs](file:///Users/imseungmin/work/orchestration/agent-of-empires/src/tmux/session.rs)에서 추출한 핵심 패턴:

#### 세션 라이프사이클

| 동작 | tmux 명령 | AoE 구현 포인트 |
|------|----------|---------------|
| **생성** | `tmux new-session -d -s {name} -c {dir} [-x W -y H] [cmd]` | detached 모드 필수, `remain-on-exit on` 설정 (프로세스 종료 후 세션 유지) |
| **존재 확인** | `tmux has-session -t {name}` | 2초 캐시로 성능 최적화 |
| **화면 캡처** | `tmux capture-pane -t {name}:^.0 -p -e -S -{lines}` | `^.0` = 첫 번째 윈도우의 첫 번째 pane (base-index 무관) |
| **텍스트 전송** | `tmux send-keys -t {name}:^.0 -l {text}` + `tmux send-keys -t {name}:^.0 Enter` | **텍스트와 Enter 분리 전송** (레이스 컨디션 방지) |
| **종료** | 프로세스 트리 kill → `tmux kill-session -t {name}` | 자식 프로세스가 SIGHUP 생존하는 문제 방지 |
| **상태 감지** | `capture_pane(50줄)` → `detect_status_from_content()` | foreground PID도 함께 전달 |

#### Python TmuxCtl 포팅 예시

```python
import subprocess
import time
from typing import Optional

class TmuxCtl:
    """AoE session.rs + ForgeFlow TmuxCtl 통합"""

    def __init__(self, session_name: str):
        self.session_name = session_name
        self._target = f"{session_name}:^.0"

    def exists(self) -> bool:
        result = subprocess.run(
            ["tmux", "has-session", "-t", self.session_name],
            capture_output=True
        )
        return result.returncode == 0

    def create(self, working_dir: str, command: Optional[str] = None,
               size: tuple[int, int] = (200, 50)) -> None:
        if self.exists():
            return
        args = [
            "tmux", "new-session", "-d",
            "-s", self.session_name,
            "-c", working_dir,
            "-x", str(size[0]), "-y", str(size[1]),
        ]
        if command:
            args.append(command)
        # remain-on-exit 설정 (세션 생성과 atomic)
        args.extend([";", "set-option", "-p", "-t",
                     self.session_name, "remain-on-exit", "on"])
        # pane-base-index 0 고정
        args.extend([";", "set-option", "-t",
                     self.session_name, "pane-base-index", "0"])
        subprocess.run(args, check=True)

    def capture_output(self, lines: int = 50) -> str:
        """AoE capture_pane 패턴: ^.0으로 첫 pane 타겟팅"""
        result = subprocess.run(
            ["tmux", "capture-pane", "-t", self._target,
             "-p", "-e", "-S", f"-{lines}"],
            capture_output=True, text=True
        )
        return result.stdout if result.returncode == 0 else ""

    def send_text_then_enter(self, text: str, delay: float = 0.1) -> None:
        """ForgeFlow 패턴: 텍스트 → 딜레이 → Enter (레이스컨디션 방지)"""
        # -l 플래그: literal 모드 (특수키가 아닌 텍스트로 전송)
        subprocess.run(
            ["tmux", "send-keys", "-t", self._target, "-l", text],
            check=True
        )
        time.sleep(delay)
        subprocess.run(
            ["tmux", "send-keys", "-t", self._target, "Enter"],
            check=True
        )

    def send_escape(self) -> None:
        subprocess.run(
            ["tmux", "send-keys", "-t", self._target, "Escape"],
            check=True
        )

    def send_backspace(self, count: int = 10) -> None:
        for _ in range(count):
            subprocess.run(
                ["tmux", "send-keys", "-t", self._target, "BSpace"],
                check=True
            )

    def kill(self) -> None:
        """AoE 패턴: 프로세스 트리 먼저 kill → 세션 삭제"""
        if not self.exists():
            return
        pane_pid = self._get_pane_pid()
        if pane_pid:
            subprocess.run(["pkill", "-TERM", "-P", str(pane_pid)],
                           capture_output=True)
        subprocess.run(
            ["tmux", "kill-session", "-t", self.session_name],
            capture_output=True
        )

    def _get_pane_pid(self) -> Optional[int]:
        result = subprocess.run(
            ["tmux", "display-message", "-t", self._target,
             "-p", "#{pane_pid}"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            try:
                return int(result.stdout.strip())
            except ValueError:
                return None
        return None
```

### 2.3 에이전트 정의 구조 (→ Python AgentRegistry로 포팅)

AoE의 [agents.rs](file:///Users/imseungmin/work/orchestration/agent-of-empires/src/agents.rs)에서 추출한 에이전트 메타데이터 구조:

```python
from dataclasses import dataclass, field
from typing import Optional, Callable
import shutil

@dataclass
class AgentDef:
    """AoE AgentDef의 Python 포팅"""
    name: str                              # "claude", "codex", "gemini"
    binary: str                            # 실행 바이너리명
    aliases: list[str] = field(default_factory=list)
    yolo_flag: Optional[str] = None        # --dangerously-skip-permissions
    yolo_env: Optional[tuple[str, str]] = None  # ("VAR", "value")
    instruction_flag: Optional[str] = None # --append-system-prompt {}
    detect_status: Optional[Callable] = None

    def is_available(self) -> bool:
        return shutil.which(self.binary) is not None

# AoE에서 추출한 에이전트 레지스트리
AGENT_REGISTRY: list[AgentDef] = [
    AgentDef(
        name="claude", binary="claude",
        yolo_flag="--dangerously-skip-permissions",
        instruction_flag="--append-system-prompt {}",
    ),
    AgentDef(
        name="codex", binary="codex",
        yolo_flag="--dangerously-bypass-approvals-and-sandbox",
        instruction_flag="--config developer_instructions={}",
    ),
    AgentDef(
        name="gemini", binary="gemini",
        yolo_flag="--approval-mode yolo",
    ),
    AgentDef(
        name="copilot", binary="copilot",
        aliases=["github-copilot"],
        yolo_flag="--yolo",
    ),
]

def resolve_agent(name_or_alias: str) -> Optional[AgentDef]:
    """AoE resolve_tool_name 포팅"""
    name_lower = name_or_alias.lower()
    for agent in AGENT_REGISTRY:
        if agent.name in name_lower:
            return agent
        for alias in agent.aliases:
            if alias in name_lower:
                return agent
    return None
```

### 2.4 유틸리티 (→ Python 공통 모듈)

AoE의 [utils.rs](file:///Users/imseungmin/work/orchestration/agent-of-empires/src/tmux/utils.rs)에서 추출:

```python
import re

def strip_ansi(text: str) -> str:
    """AoE strip_ansi 포팅: ANSI escape + OSC sequence 제거"""
    # CSI sequences: \x1b[...m, \x1b[...H 등
    text = re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', text)
    # OSC sequences: \x1b]...BEL
    text = re.sub(r'\x1b\].*?\x07', '', text)
    return text

def sanitize_session_name(name: str, max_len: int = 20) -> str:
    """AoE sanitize_session_name 포팅"""
    safe = "".join(
        c if c.isalnum() or c in "-_" else "_"
        for c in name
    )
    return safe[:max_len]
```

---

## 3. 아키텍처 결정사항 매핑

reference 문서들에서 확정된 결정사항과 AoE 분석 결과를 교차 매핑:

### 3.1 워커 실행 방식

| 역할 | 방식 | AoE 참고 | ForgeFlow 참고 |
|------|------|---------|---------------|
| **Implementer** | PTY 대화형 (tmux + pexpect) | `session.rs`: `create()` + `send_keys()` + `capture_pane()` | CLIAdapter + 폴링 루프 |
| **Reviewer** | one-shot (`-p` 플래그) | — (AoE에는 없음) | — (ForgeFlow에도 없음, 자체 구현) |
| **Verifier** | CLI 명령 (lint/test/typecheck) | — | — (자체 구현) |
| **Task Generator** | one-shot | — | — (자체 구현) |

### 3.2 상태 관리

| 컴포넌트 | 결정 | 레퍼런스 |
|---------|------|---------|
| **SSOT** | `state.json` (workflow state) | oh-my-opencode `boulder.json` |
| **태스크 원장** | `tasks/*.json` | oh-my-opencode Task System |
| **산출물** | `artifacts/` 디렉토리 | Codex durable project memory |
| **이벤트 로그** | `events/eventlog.jsonl` | Codex `--json` JSONL 이벤트 |

### 3.3 상태 감지 전략 (AoE 분석 결과 반영)

> [!IMPORTANT]
> AoE는 두 가지 상태 감지 방식을 사용한다. 우리 시스템에도 이 이중 전략을 채택하는 것이 안정적이다.

| 방식 | 대상 CLI | 장점 | 단점 |
|------|---------|------|------|
| **Hook 기반** (파일 감시) | Claude, Gemini, Cursor | 정확도 높음, pane 파싱 불필요 | CLI 설정 파일 수정 필요 |
| **Pane 파싱** (tmux capture-pane) | Codex, OpenCode, Copilot, Vibe, Pi | 설정 없이 작동 | 출력 패턴 변경 시 깨짐 |

우리 시스템은 **PTY 대화형이 핵심**이므로 pane 파싱이 기본이지만, Claude/Gemini의 경우 hook 기반도 병행할 수 있다.

---

## 4. ForgeFlow 패턴과의 통합 설계

### 4.1 메인 폴링 루프 (ForgeFlow + AoE 통합)

```
ForgeFlow 기본:                      + AoE 상태 감지 통합:
┌──────────────────┐                 ┌──────────────────────────────┐
│ while True:      │                 │ while True:                  │
│   output =       │  ← AoE 패턴 →  │   output = tmux.capture(50)  │
│     capture()    │                 │   status = adapter.detect(   │
│   if prompt:     │                 │     output)                  │
│     cmd = rule() │                 │   if status == WAITING:      │
│     send(cmd)    │                 │     cmd = rule_engine.next(  │
│   elif timeout:  │                 │       output, phase)         │
│     recover()    │                 │     tmux.send_then_enter(cmd)│
│   else:          │                 │   elif status == RUNNING:    │
│     wait()       │                 │     wait(poll_interval)      │
└──────────────────┘                 │   elif timeout_exceeded:     │
                                     │     recover(tmux)            │
                                     │   else: # IDLE              │
                                     │     handle_idle(phase)       │
                                     └──────────────────────────────┘
```

### 4.2 Rule System + Phase 전환

```python
# ForgeFlow Rule에 phase 개념 추가
@dataclass
class Rule:
    phase: str                     # "implement", "review", "verify"
    check: Callable[[str], bool]   # 출력 기반 조건
    action: str                    # 다음 명령 또는 phase 전환
    priority: int = 0

RULES = [
    # Implement phase
    Rule("implement", lambda o: "All tests passed" in o,
         action="PHASE:review", priority=10),
    Rule("implement", lambda o: "FAIL" in o,
         action="fix the failing test", priority=5),

    # Review phase (one-shot이므로 별도 처리)
    Rule("review", lambda o: "PASS" in o,
         action="PHASE:verify", priority=10),
    Rule("review", lambda o: "FAIL" in o,
         action="PHASE:fix", priority=10),

    # Verify phase
    Rule("verify", lambda o: all exit codes == 0,
         action="PHASE:done", priority=10),
    Rule("verify", lambda o: any exit code != 0,
         action="PHASE:fix", priority=10),
]
```

---

## 5. AoE에서 발견한 추가 패턴

### 5.1 YOLO 모드 (자동 승인)

AoE는 모든 에이전트에 YOLO(자동 승인) 모드를 지원한다. orchestrator가 PTY 세션을 자율 제어할 때 **승인 프롬프트에서 멈추는 것을 방지**하는 데 필수:

| CLI | YOLO 플래그 |
|-----|-----------|
| Claude | `--dangerously-skip-permissions` |
| Codex | `--dangerously-bypass-approvals-and-sandbox` |
| Gemini | `--approval-mode yolo` |
| Copilot | `--yolo` |
| Cursor | `--yolo` |
| OpenCode | 환경변수 `OPENCODE_PERMISSION='{"*":"allow"}'` |
| Pi | 기본 YOLO (옵션 불필요) |

> [!WARNING]
> PTY 대화형에서 YOLO 모드를 쓰지 않으면, 매번 승인 프롬프트에서 `send_keys("y")` 같은 조작이 필요해진다. YOLO 모드를 기본 활성화하는 것이 안정성에 유리하다.

### 5.2 세션 이름 규칙

AoE 패턴: `{prefix}_{sanitized_title}_{truncated_id}`

우리 시스템 적용:
```
orch_implement_claude_abc123de
orch_review_gemini_abc123de
orch_verify_abc123de
```

### 5.3 프로세스 트리 정리

AoE가 세션 kill 시 **프로세스 트리를 먼저 정리**하는 패턴이 중요하다. AI CLI는 내부적으로 자식 프로세스를 spawn하는데, tmux의 SIGHUP만으로는 정리되지 않을 수 있다.

---

## 6. 리스크 및 검증 실험

### 6.1 높은 리스크

| # | 리스크 | 검증 방법 | 레퍼런스 |
|---|-------|---------|---------|
| R1 | **PTY 프롬프트 감지 실패** — CLI 버전 업데이트로 출력 패턴 변경 | `status_detection` 단위 테스트 + 실제 CLI 출력 수집 | AoE `status_detection.rs` 테스트 참고 |
| R2 | **tmux send-keys 레이스컨디션** — 명령이 중간에 짤리거나 두 번 입력 | 텍스트/Enter 분리 전송 + 딜레이 조절 실험 | AoE/ForgeFlow 모두 동일 패턴 |
| R3 | **세션 hang** — AI CLI가 응답 중지 | 타임아웃 + ESC → Backspace 점진적 복구 | ForgeFlow 타임아웃 복구 패턴 |

### 6.2 중간 리스크

| # | 리스크 | 검증 방법 |
|---|-------|---------|
| R4 | **상태 파일 불일치** — 세션 crash 후 state.json과 실제 진행 불일치 | INIT/RESUME 모드 분리 + append-only 이벤트 로그 |
| R5 | **멀티 세션 충돌** — implement/review 세션이 같은 파일 동시 수정 | 역할별 세션 격리 + 파일 잠금 |
| R6 | **ANSI 코드 오염** — capture-pane 출력에 ANSI가 섞여 패턴 매칭 실패 | `strip_ansi()` 전처리 (AoE 패턴 활용) |

### 6.3 우선 검증 실험 (conversation-summary 기반)

| # | 실험 | 목표 | 소요 시간 |
|---|------|------|---------|
| E1 | **Claude PTY 상태 감지** | `claude` 실행 → capture-pane → `detect_status()` 정확도 검증 | ~1h |
| E2 | **Gemini one-shot JSON 출력** | `gemini -p "..." --output-format json` 으로 구조화 리뷰 결과 수신 | ~1h |
| E3 | **state.json 재개 루프** | INIT/RESUME 분기 + 태스크 진행도 추적 | ~2h |
| E4 | **tmux send-keys 안정성** | 50회 연속 명령 전송 → 성공률/레이스컨디션 발생률 측정 | ~1h |
| E5 | **YOLO 모드 + PTY 자동 루프** | Claude `--dangerously-skip-permissions` + 자동 명령 3회 전송 | ~1h |

---

## 7. 구현 모듈 매핑

최종적으로 구현할 Python 모듈과 레퍼런스 소스 매핑:

```
orchestration/
├── cli.py                  # typer/click 기반 CLI 진입점
├── orchestrator.py         # 메인 상태 머신 + 폴링 루프
│                           #   ← ForgeFlow 메인 루프
│                           #   ← oh-my-opencode boulder.json 패턴
├── state/
│   ├── workflow.py         # state.json 관리 (SSOT)
│   │                       #   ← oh-my-opencode boulder.json
│   ├── task.py             # tasks/*.json 태스크 원장
│   │                       #   ← oh-my-opencode Task System
│   └── events.py           # eventlog.jsonl 이벤트 로거
├── workers/
│   ├── base.py             # Worker ABC
│   ├── implement.py        # PTY 대화형 워커
│   │                       #   ← ForgeFlow CLIAdapter
│   │                       #   ← AoE status_detection
│   ├── review.py           # one-shot 리뷰 워커
│   │                       #   ← deep-research-report (claude -p, gemini -p)
│   └── verify.py           # CLI 명령 실행 워커
├── adapters/
│   ├── base.py             # CLIAdapter ABC
│   │                       #   ← ForgeFlow CLIAdapter
│   │                       #   ← AoE status_detection 패턴
│   ├── claude.py           # Claude 상태 감지 + 명령 구성
│   ├── codex.py            # Codex 상태 감지 + 명령 구성
│   ├── gemini.py           # Gemini 상태 감지 + 명령 구성
│   └── registry.py         # AgentRegistry
│                           #   ← AoE agents.rs
├── tmux/
│   ├── session.py          # TmuxCtl 세션 관리
│   │                       #   ← AoE session.rs
│   │                       #   ← ForgeFlow TmuxCtl
│   └── utils.py            # strip_ansi, sanitize_name
│                           #   ← AoE utils.rs
├── rules/
│   ├── engine.py           # Rule 매칭 엔진
│   │                       #   ← ForgeFlow Rule System
│   └── default_rules.py    # 기본 규칙셋
├── config.py               # 워커 매핑/설정  
│                           #   ← conversation-summary 기본 매핑
└── tui/                    # TUI 관제판 (후순위)
    └── dashboard.py
        #   ← oh-my-opencode-dashboard
```

---

## 8. 결론

### 핵심 포인트

1. **AoE의 최대 가치**: 8개 AI CLI에 대한 검증된 상태 감지 패턴 + YOLO 모드 플래그 + tmux 세션 관리 엣지케이스 처리
2. **ForgeFlow의 최대 가치**: PTY 폴링 루프 + Rule System + 타임아웃 복구 — 자동화의 뼈대
3. **oh-my-opencode의 최대 가치**: 상태 머신 설계 + 태스크 원장 + INIT/RESUME 패턴 — 오케스트레이션의 뇌
4. **deep-research-report의 최대 가치**: headless JSON 인터페이스 정리 — reviewer/verifier one-shot 구현의 기반

### 다음 단계

이 리포트의 패턴들을 기반으로 **PRD → 아키텍처 설계**로 진행하면, 각 모듈의 구현 시 해당 레퍼런스를 직접 참조하면서 개발할 수 있다.
