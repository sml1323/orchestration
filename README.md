# orch — SDD Workflow Orchestrator

SDD(Spec-Driven Development) 워크플로우를 AI CLI 에이전트를 통해 자동 순차 실행하는 Python CLI 도구.

## Features

- **Agent Registry**: Claude, Codex, Gemini, Copilot, OpenCode, Cursor, Vibe, Pi 지원 (AoE 포팅)
- **tmux 기반 제어**: PTY 대화형 세션 관리 (AoE 패턴)
- **SDD 상태 머신**: PLAN → IMPLEMENT → REVIEW → VERIFY → FIX → DONE
- **Rule Engine**: 출력 기반 자동 명령 결정 (ForgeFlow 패턴)
- **파일 기반 상태 지속성**: state.json SSOT, INIT/RESUME 패턴

## MVP Scope

- `run manifest + workflow prompt files` 기반 실행
- `claude`, `codex`, `gemini` 실제 CLI 세션 지원
- raw `tmux` 기반 session transport
- task queue 순차 실행만 지원
- 각 step은 새 세션, 각 task는 전용 git worktree 사용
- `WAITING_INPUT` 상태 surface 후 `input` / `resume`로 재개

## CLI

```bash
python3 -m orch run examples/demo-manifest.yaml
python3 -m orch status --workspace .
python3 -m orch attach task-1 --workspace .
python3 -m orch input demo-run task-1 create-task --text "continue" --workspace .
python3 -m orch resume demo-run --workspace .
python3 -m orch stop demo-run --workspace .
```

## State Layout

```text
.orch/
  workflow_state.json
  tasks/
  artifacts/
  events/eventlog.jsonl
  locks/
```

## Demo Workflow

shipped demo workflow는 다음 step graph를 사용합니다.

1. `create-task` → Codex
2. `implement` → Codex
3. `review` → Gemini
4. `verify` → shell commands

샘플 manifest는 [examples/demo-manifest.yaml](/Users/imseungmin/work/orchestration/examples/demo-manifest.yaml)에 있습니다.

## Smoke Test

```bash
./scripts/live-smoke.sh
```

요구 사항:

- manifest에서 참조하는 CLI (`codex`, `gemini` 등), `tmux`, `python3`, `git` 설치
- CLI login 완료
- 현재 workspace에 최소 1개 git commit 존재
