# CLI Orchestration Runtime — 대화 정리

> 2026-03-21 대화 요약  
> 입력 문서: `orchestration Research Dashboard.html`, `deep-research-report.md`, `ai_sdd_workflow_summary.docx`

---

## 1. 프로젝트 목표

Codex/Claude/Gemini CLI를 감싸는 **Orchestration Runtime + TUI**를 구현.  
핵심: 멀티-AI 분업(구현/리뷰/검증) + 외부 상태 관리 + 자동 루프

---

## 2. SDD 프레임워크 결정

### 후보 4개 비교

| 항목 | **GSD 2** | **BMAD v6** | **Superpowers** | **Spec Kit** |
|------|-----------|-------------|-----------------|-------------|
| GitHub | `gsd-build/gsd-2` | `bmad-code-org/BMAD-METHOD` | `obra/superpowers` | `github/spec-kit` |
| 설치 | `npm i -g gsd-pi` | `npx bmad-method install` | Claude Marketplace | `uv tool install specify-cli` |
| 핵심 구조 | Milestone→Slice→Task | Analysis→Planning→Impl | brainstorm→plan→TDD→review | specify→plan→tasks→implement |
| 자동화 | `/gsd auto` 완전 자율 | 워크플로우 기반 | subagent-driven-dev | 단계별 slash command |
| Headless/CI | ✅ `gsd headless` | △ | △ | △ |
| Code Review | verification ladder | `bmad-code-review` skill | `requesting-code-review` | plan validation |

### 결정

- **GSD가 가장 적합**하지만, **OAuth 인증 문제로 직접 런타임으로 사용 불가** (Gemini/Claude가 GSD OAuth 차단)
- → **GSD의 설계 패턴만 차용** + 직접 orchestrator 구현 (옵션 B)
- **리뷰 skill**: BMAD의 `bmad-code-review` 또는 Superpowers의 `requesting-code-review`를 프롬프트 파일로 가져와서 적용
- **TDD skill**: Superpowers의 `test-driven-development` 필요 시 차용

### GSD에서 가져올 개념 (코드가 아닌 설계 패턴)

| 개념 | 적용 방법 |
|------|----------|
| Milestone → Slice → Task 계층 | 상태 파일에 반영 |
| `STATE.md` + `PROJECT.md` 패턴 | `state.json` 기반 SSOT |
| verification ladder | 품질 게이트 (lint→test→behavioral→human) |
| per-phase model selection | config에서 phase별 AI 지정 |
| fresh context window per task | CLI 호출 시 세션 분리 |

---

## 3. 구현 언어/런타임 결정

**Python CLI 오케스트레이터** (`typer`/`click` 기반)

| 이유 | 설명 |
|------|------|
| ai_sdd_workflow_summary 결론 | "대단위 루프는 외부 Python CLI로 구현한다" |
| PTY 제어 | `pexpect` 라이브러리가 최적 |
| 프로토타이핑 속도 | MVP에 가장 빠름 |

---

## 4. AI Worker 역할 — 유연한 매핑

### 핵심 원칙
- **AI 역할은 config로 자유롭게 변경 가능** (하드코딩 X)
- **유일한 규칙**: reviewer ≠ implementer (같은 AI는 공격적 리뷰 어려움, BMAD 권장)
- 리뷰는 직접 구현하는 게 아니라 **SDD 프레임워크의 기존 skill을 탑재**

### 기본 매핑 (변경 가능)

```yaml
workers:
  implement:
    ai: claude           # 어떤 AI든 가능
    mode: persistent     # PTY 대화형 세션 (토큰 효율)
  review:
    ai: gemini           # implement와 다른 AI 필수
    mode: one-shot       # -p (1회성)
    skill: bmad-code-review
  task-gen:
    ai: codex
    mode: one-shot
  verify:
    type: command        # AI 아님
    commands: [lint, test, typecheck]
```

---

## 5. `-p` (one-shot) vs PTY (대화형) 결정

### 문제

`-p` (pipe/headless) 모드는 **one-shot** → 매번 새 세션 → **prompt caching 혜택 0**

```
One-shot 반복 10회: spec(2k) + diff(3k) + 피드백(1k) = 매번 6k → 60k 토큰 낭비
Interactive 10회: 6k + (9 × 1k) = 15k 토큰 (캐시 활용)
```

### 결론

| 역할 | 방식 | 이유 |
|------|------|------|
| **Implementer** | **PTY 대화형** (pexpect) | 반복 수정 루프 → 캐시 + 컨텍스트 유지 필수 |
| **Reviewer** | `-p` one-shot OK | 1회성이라 캐시 불필요 |
| **Task 생성** | `-p` one-shot OK | 1회성 |

### API 직접 호출?
- `cache_control` 파라미터로 수동 캐시 제어 가능
- 하지만 **API 비용 발생** → 예산 제약으로 제외
- PTY 대화형이 비용 없이 캐시 혜택을 받는 현실적 선택

---

## 6. PTY 대화형 구현 참고 프로젝트

### ForgeFlow — 핵심 레퍼런스

**Repo**: `Kingson4Wu/ForgeFlow` (Python, tmux 기반)

#### 5가지 핵심 패턴

**① CLIAdapter 인터페이스**
```python
class CLIAdapter(ABC):
    def is_input_prompt(self, output) -> bool: ...      # 입력 대기중?
    def is_input_prompt_with_text(self, output) -> bool: ... # 미완료 입력?
    def is_task_processing(self, output) -> bool: ...    # 처리중?
    def is_ai_cli_exist(self, output) -> bool: ...       # CLI 실행중?
    def wants_ansi(self) -> bool: ...                    # ANSI 포함 캡처?
```
→ Claude/Gemini/Codex 각각의 프롬프트 정규식만 구현하면 됨.

**② TmuxCtl — tmux 제어 래퍼**
```python
send_text_then_enter(text)  # 텍스트 + 0.1초 대기 + Enter (레이스컨디션 방지)
capture_output()            # capture-pane -p (화면 캡처)
send_escape()               # ESC (모달 탈출)
send_backspace(count)       # Backspace (미완료 입력 정리)
```

**③ Rule System — 출력 기반 명령 결정**
```python
Rule(check=lambda out: "FAIL" in out, command="fix the failing test")
Rule(check=lambda out: "All tasks completed" in out, command=None)  # 중단
# 매칭 없으면 기본 "continue" 전송
```
→ CLI별 룰을 동적 임포트로 분리, priority 기반 순차 매칭

**④ 메인 폴링 루프**
```
while True:
    output = capture_output()
    if is_input_prompt(output):
        cmd = next_command(output, rules)
        send_text_then_enter(cmd)
    elif timeout_exceeded:
        recover_from_timeout()
    else:
        wait(poll_interval)
```

**⑤ 타임아웃 복구**
```
CLI hang 시: ESC → 점진적 Backspace(10→20→...→200) → "continue" 재전송
```

### ForgeFlow와 우리의 차이

ForgeFlow = "단일 AI CLI 자동화"  
우리 = ForgeFlow 기반 + **멀티-AI 분업 + 외부 state.json + phase 전환**

---

### pexpect-mcp

**Repo**: `mitsuhiko/pexpect-mcp`
- tmux 없이 pexpect를 MCP Server로 감쌈
- `pexpect_tool(code, timeout)` 하나로 PTY 세션 제어
- 장점: 순수 Python, 세밀한 제어
- 단점: 화면 확인 불가

### oh-my-openagent

**Repo**: `chigwell/oh-my-openagent`
- 각 sub-agent를 별도 tmux pane에 자동 spawn
- 메인 orchestrator(Sisyphus)가 task 분배
- 실시간 모니터링 + 자동 pane close

---

## 7. 최종 아키텍처 요약

```
┌──────────────────────────────────────────────────────┐
│      Python CLI Orchestrator (GSD 패턴 차용)          │
│      state.json 기반 상태 머신 (SSOT)                 │
│      plan → implement → review → verify → fix        │
├──────────┬───────────────┬───────────────────────────┤
│  Phase   │  실행 방식     │  도구                     │
├──────────┼───────────────┼───────────────────────────┤
│ IMPLEMENT│ PTY 대화형     │ tmux + pexpect + Claude   │
│ REVIEW   │ one-shot -p   │ Gemini/다른 AI             │
│ VERIFY   │ CLI 명령      │ ruff/mypy/pytest (exit code)│
│ FIX      │ PTY 재사용    │ 같은 implement 세션         │
└──────────┴───────────────┴───────────────────────────┘

리뷰 skill: BMAD bmad-code-review OR Superpowers requesting-code-review
TDD skill: Superpowers test-driven-development (선택)
TUI: Python textual (후순위, state.json 읽기 전용)
```

---

## 8. 다음 단계 (TODO)

- [ ] `state.json` 스키마 정의
- [ ] CLIAdapter 구현 (Claude/Gemini/Codex 프롬프트 패턴 정규식)
- [ ] TmuxCtl 래퍼 구현 (ForgeFlow 참고)
- [ ] Rule System + phase 전환 로직
- [ ] 메인 폴링 루프 + 타임아웃 복구
- [ ] 리뷰 skill 프롬프트 파일 작성 (BMAD/Superpowers 차용)
- [ ] 품질 게이트 스크립트 (lint/test/typecheck)
- [ ] TUI 관제판 (후순위)
