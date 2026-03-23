# Codex·Claude·Gemini CLI를 감싸는 Orchestration Runtime + TUI 구현 가능성 기술 리서치

## A. 핵심 결론

당신이 구상한 “Codex/Claude/Gemini CLI를 바깥에서 감싸는(wrapper) orchestration runtime + TUI”는 **기술적으로 구현 가능**하다. 다만 “tmux/PTY로 화면을 조종해서 자동화한다”가 핵심이 되면 불안정성이 급증하므로, **가능한 한 각 CLI가 제공하는 ‘헤드리스/비대화형 + 구조화 출력(JSON/JSONL)’ 인터페이스를 기본 채널로 삼고, tmux/PTY는 “사람이 개입해야 하는 상호작용(승인·디버거·TUI 앱)”을 위한 보조 채널로 두는 아키텍처**가 현실적이다. Codex는 `codex exec` 기반의 비대화형 실행과 JSONL 이벤트 스트림, 세션 resume를 공식 제공한다. citeturn17view0turn9view0 Claude Code도 `claude -p`(print/headless)와 `--output-format json|stream-json`, 세션 resume(`-r`) 및 다양한 플래그를 제공한다. citeturn9view1turn15view0 Gemini CLI 역시 `-p/--prompt` 기반 비대화형 실행과 `--output-format`(JSON/streaming JSON), 설정 계층, 세션/체크포인트 관리가 문서화돼 있다. citeturn14view0turn14view1turn14view2

“세션 지속성”과 “상태 지속성”은 분리해서 설계해야 한다. Codex의 장기 작업 사례에서도 핵심은 모델 내부 기억이 아니라 **Prompt/Plan/Status를 파일로 외부화(durable project memory)**하여 반복적으로 참조하게 만드는 것이었다. citeturn11view0 이 패턴은 oh-my-codex의 `.omx/state/`·notepad·project memory 구조, oh-my-opencode의 `.sisyphus/boulder.json`·plan/노트·Tasks JSON 저장 구조와 정확히 같은 방향이다. citeturn12view2turn5view0turn6view2

따라서 MVP는 다음처럼 잡는 것이 리스크를 가장 빨리 줄인다.

- **State plane(외부 상태)**: 작업 단계(phase), 태스크, 산출물(리뷰/검증 결과), 이벤트 로그를 파일/디렉토리로 “단정적(append-only)·재현 가능”하게 저장. oh-my-opencode가 plan을 `.sisyphus/plans/*.md`로 두고, 진행/세션 연속성을 `.sisyphus/boulder.json`로 추적하는 방식이 좋은 레퍼런스다. citeturn5view0  
- **Worker plane(실행자)**: 구현(implement)은 “도구 실행/수정/재시도/검증”이 반복되므로 **세션 재개(resume) 가능한 채널**이 유리하다. Codex는 `codex exec resume`로 이전 비대화형 세션을 이어갈 수 있다. citeturn17view0  
- **Review plane(리뷰어)**: 리뷰는 대개 한 번의 입력(변경 diff + 체크리스트)으로 충분한 경우가 많아 **one-shot(예: `claude -p`, `gemini -p`)**이 비용·복잡도 측면에서 유리하다. Claude는 JSON/stream-json 출력으로 자동 파싱을 지원한다. citeturn9view1turn15view0 Gemini도 headless JSON/JSONL 출력이 문서화돼 있다. citeturn14view0turn14view1  
- **TUI**: “엔진”이 아니라 “관제판(control plane/HUD)”으로 두는 것이 유리하다. 실제로 oh-my-opencode-dashboard는 로컬 read-only 대시보드로서 `.sisyphus/boulder.json`와 OpenCode 저장소(DB/파일)를 읽어 진행/상태를 보여주되, 프롬프트나 도구 출력 원문을 렌더링하지 않는 방향을 목표로 한다. citeturn1view4

## B. 사례별 비교

oh-my-codex(OMX)와 oh-my-opencode(Oh My OpenCode)는 “단순히 CLI를 더 예쁘게 감싼 것”이 아니라, **상태·태스크·모드·검증을 외부화하고, 여러 워커를 통제하는 운영 레이어(runtime/control plane)**를 올린 사례로 볼 수 있다. 당신이 만들려는 wrapper의 방향과 매우 가깝다.

**oh-my-codex(OMX)가 Codex 위에 얹는 레이어(핵심 요지)**  
OMX는 Codex CLI를 직접 재구현하기보다, tmux 기반 팀 세션과 단계 파이프라인을 통해 “큰 작업을 운영 가능한 단위로 관리”한다. 특히 (1) 팀 작업을 `team-plan → team-prd → team-exec → team-verify → team-fix`처럼 **명시적 단계**로 쪼개고, (2) 해당 라이프사이클을 `.omx/state/`에 저장해 재개 가능하게 하며, (3) notepad/project-memory 같은 파일 기반 기억을 둔다. citeturn12view2 또한 워커를 별도 git worktree로 격리하고, state root를 공유해 **dispatch/task claim/mailbox/lifecycle 업데이트가 worktree 간 일관되게 동작**하도록 한다. citeturn12view0turn12view2  
중요한 관찰점은, OMX가 “tmux로 여러 CLI를 띄우기만” 하는 것이 아니라, **Team CLI API(안정적 JSON 기반 상태 전이)**를 강조하며 태스크 생성/클레임/상태 전이를 구조화한다는 점이다. 이는 “키 입력 주입을 최소화하고, 상태 기반 orchestration을 중심으로” 설계하는 전형적인 방향이다. citeturn12view2

**oh-my-opencode가 상위 에이전트로 하위 에이전트를 orchestration하는 방식(핵심 요지)**  
oh-my-opencode 문서는 orchestration을 “계획(Planning)과 실행(Execution)의 분리”로 정의한다. Prometheus(Planner)는 **read-only로 `.sisyphus/` 아래의 계획 문서만 생성**하고, Atlas(Conductor)는 계획을 읽고 작업을 분해·위임·검증하되 “코드 수정은 반드시 워커에 위임”하도록 강제한다. citeturn5view0 이 separation-of-duties(역할 분리)는 당신이 말한 “orchestrator와 implement가 같은 AI여도 되지만 같은 세션이면 안 된다”와 구조적으로 동일한 문제의식이다.  
또한 `/start-work`는 `.sisyphus/boulder.json` 존재 여부로 **INIT/RESUME 모드**를 갈라, crash/로그아웃 이후에도 계획 진행도를 계산하고 남은 태스크를 이어가는 흐름을 문서로 명확히 제시한다. citeturn5view0  
태스크 추적은 “세션 메모리” 대신 `.sisyphus/tasks/`에 JSON 파일로 저장되는 Task System 형태로 외부화되며, `blockedBy` 같은 의존관계로 병렬/순차 실행을 제어한다. citeturn6view2

**세션 지속성·task routing·verification·retry·cleanup을 어떻게 푸는가(두 사례의 공통점)**  
- 둘 다 “세션이 끝나도 남는 파일 기반 상태”를 핵심으로 둔다: OMX는 `.omx/state/` 및 notepad/project-memory를, oh-my-opencode는 `.sisyphus/boulder.json`, plan 파일, notepads, tasks JSON을 중심으로 삼는다. citeturn12view2turn5view0turn6view2  
- 둘 다 “무한 루프형 지속 모드(ralph/boulder)”로 ‘완료 조건(verification)’을 강하게 요구한다. OMX의 Ralph는 “목표가 검증될 때까지 계속”하는 persistence mode로 설명된다. citeturn12view2 oh-my-opencode엔 ralph-loop·todo 지속 강제 같은 훅/메커니즘이 문서화돼 있다. citeturn6view2  
- 둘 다 “팀/워커 실행은 tmux 같은 지속 터미널을 활용”하면서도, 중요한 통제는 “상태·태스크·훅·API” 레이어로 올린다. oh-my-opencode는 tmux 명령(send-keys/capture-pane 등)을 통한 interactive_bash 패턴을 예시로 든다. citeturn6view2 OMX 역시 tmux 팀·HUD·resume 같은 운영 명령을 전면에 둔다. citeturn12view2

**단순 parallel fanout vs 진짜 orchestration의 차이(사례 기반 정의)**  
- **Fanout(병렬 팬아웃)**: “여러 에이전트를 동시에 돌리고, 결과를 모아 요약”하는 수준. Codex의 subagents는 “병렬로 subagent를 띄우고 결과를 모아 하나의 응답으로 반환”하는 전형적 fanout의 정의를 제공한다. citeturn11view1 이 레벨은 ‘단기 병렬 탐색/리뷰’에 매우 유용하지만, “작업 진행 상태, 의존성, 재시도, 품질 게이트, 중단/재개”가 외부 상태로 체계화돼 있지 않으면 결국 대화 컨텍스트에 과의존하게 된다.  
- **Orchestration(오케스트레이션)**: fanout + (a) 계획·실행 분리, (b) 단계/상태머신, (c) 태스크 원장(ledger)과 클레임(소유권), (d) 검증/수정 루프, (e) 재개(resume) 가능한 durable state. oh-my-opencode는 plan→/start-work→boulder.json 기반 RESUME, Task JSON 저장, Momus 검토 루프 등의 구조로 “진짜 orchestration”을 구체화한다. citeturn5view0turn6view2 OMX도 팀 파이프라인과 `.omx/state/` 기반 재개, task claim/mailbox 언급, “durable lifecycle”을 강조한다. citeturn12view2turn12view0

## C. 내가 배워야 할 핵심 패턴

당신이 “지금 바로 만들 수 있는 구조”를 원한다면, 다음 패턴을 ‘개념’이 아니라 ‘파일·프로토콜·상태전이’로 몸에 익히는 게 중요하다.

첫째, **Durable project memory(파일 기반 기억) + Plan/Verify 루프**. Codex 장기 작업 실험에서 핵심 기술로 “spec/plan/constraints/status를 마크다운 파일로 고정해 반복 참조”하는 방식을 명시했다. citeturn11view0 이는 “세션 지속성”이 약해져도(컨텍스트 압축/세션 종료) “상태 지속성”으로 복구되는 가장 강력한 패턴이다.

둘째, **계획과 실행의 분리(서로 다른 세션/역할)**. oh-my-opencode는 Planning Layer(Prometheus)와 Execution Layer(Atlas), Worker Layer를 분리하고, Planner를 read-only로 제한하며, Orchestrator가 ‘직접 코드를 쓰지 못하게’ 강제한다. citeturn5view0 이 패턴은 “orchestrator와 implement가 같은 모델이어도 세션이 달라야 한다”는 요구를 자연스럽게 만족시킨다.

셋째, **태스크 원장(Task ledger)과 의존성(Dependency)로 병렬성을 ‘통제’**. oh-my-opencode의 Task System은 태스크를 파일로 저장하고, `blockedBy`로 의존성을 표현해 “가능한 것은 병렬로, 막힌 것은 대기”를 자동 최적화한다. citeturn6view2 이것이 “parallel fanout(그냥 동시에 돌림)”과 “orchestration(상태 기반 병렬 제어)”의 핵 차이다.

넷째, **구조화 출력(JSON/JSONL) 기반 통합**.  
- Codex는 `codex exec --json`에서 실행 중 모든 이벤트를 JSONL로 내보내고, 스키마 기반 output(`--output-schema`)까지 지원한다. citeturn17view0  
- Claude Code는 `claude -p`에 `--output-format json|stream-json` 및 JSON Schema 검증 출력까지 제공한다. citeturn9view1turn15view0  
- Gemini CLI도 headless 모드와 JSON/streaming JSON 출력 형식을 문서화한다. citeturn14view0turn14view1  
이런 “머신-리더블 인터페이스”가 존재하는 순간, tmux send-keys/스크린 스크래핑은 ‘주 수단’이 아니라 ‘탈출구(fallback)’로 내려가는 게 맞다.

다섯째, **승인/권한(approvals)을 ‘상태 이벤트’로 다루기**. Codex는 non-interactive에서 승인 프롬프트가 뜰 수 없으면 실패로 돌아가고 상위 워크플로우로 오류를 올린다고 명시한다. citeturn11view1turn17view1 즉 “승인 대화”도 하나의 상태 이벤트이고, orchestrator는 이를 “대기/사용자 개입 필요”로 표기할 수 있어야 한다.

여섯째, **“Conductor, not performer” 운영 규율**. OMX는 “코드를 직접 바꾸지 말고(NEVER), 항상 위임”이라는 지휘자 철학을 문서의 핵 원칙으로 둔다. citeturn12view2 이 규율은 오케스트레이션 시스템에서 품질과 재현성을 크게 올린다(특히 상태파일 기반 재개 시).

## D. 내 프로젝트용 권장 아키텍처

여기서는 “당신이 제시한 구조”를 그대로 반영하되, 실제 구현 난이도를 낮추는 방향으로 권장안을 제시한다. 핵심 목표는 **(1) 상태 지속성(state persistence)을 런타임 파일로 완전히 분리하고, (2) 구현/리뷰/검증을 서로 다른 세션으로 분리하며, (3) TUI는 관제판으로만 두는 것**이다.

### 권장 MVP 구조의 골자

**Orchestrator(메인)**
- 단일 프로세스(예: Rust/Go/Node 중 택1)로 “Ralph-style loop(계속 굴리는 boulder)”를 돌린다. OMX의 Ralph처럼 “검증이 끝날 때까지 반복”이라는 루프 모델이 이미 현업 레퍼런스로 존재한다. citeturn12view2turn6view2  
- orchestrator는 **상태 머신**으로 동작한다: `plan → implement → review → verify → (fix|done)`.

**State plane(파일/디렉토리)**
- oh-my-opencode의 `.sisyphus/boulder.json`처럼 “현재 활성 plan/진행도/연관 세션들”을 기록하는 `workflow_state.json`이 필요하다. citeturn5view0  
- oh-my-opencode의 Task System처럼 태스크는 파일로 저장(append/update)하고 의존성을 명시한다. citeturn6view2  
- Codex 장기 실행 사례처럼 “Prompt.md/Plan.md/Implement.md/Status.md” 같은 durable memory 파일 묶음을 둔다. citeturn11view0  

권장 디렉토리 예시(프로젝트 루트 하위):

```text
.orch/
  workflow_state.json
  plans/
    2026-03-20T12-00Z_plan.md
  tasks/
    T-0001.json
    T-0002.json
  mailbox/
    to_implement.md
    to_review_claude.md
    to_review_gemini.md
  artifacts/
    implement/
      last_patch.diff
      codex_session.jsonl
    review/
      claude_review.json
      gemini_review.json
      merged_verdict.md
    verify/
      commands.txt
      results.jsonl
  events/
    eventlog.jsonl
  locks/
    workflow.lock
```

이 모델은 ‘세션 지속성’(각 CLI의 대화/스레드)과 ‘상태 지속성’(프로젝트 진행 정의)을 강하게 분리한다. Codex도 “에이전트 루프는 외부화된 상태(파일·리포지토리·출력)”를 통해 장기 일관성을 얻는다고 설명한다. citeturn11view0turn17view0

**Worker plane(Implement/Review/Verify)**  
- Implement(Codex CLI): 우선은 **`codex exec` + resume** 중심으로 가는 것이 MVP에 유리하다. `codex exec`는 비대화형으로 실행되며, 진행은 `stderr`, 최종 결과는 `stdout`로 분리되고, `--json`으로 모든 이벤트를 JSONL로 받을 수 있으며, `resume --last`로 이어가기까지 제공한다. citeturn17view0 또한 작업별로 스키마 출력(`--output-schema`)을 강제할 수 있어 “오케스트레이터가 믿고 파싱 가능한 최종 결과”를 만들기 쉽다. citeturn17view0turn9view0  
- Review(Claude Code CLI, Gemini CLI): one-shot을 기본으로 시작하는 게 좋다. Claude는 `claude -p`가 공식적인 headless 실행이며 JSON/stream-json 등 구조화 출력이 가능하다. citeturn9view1turn15view0 Gemini도 `-p/--prompt`와 `--output-format json`이 문서화돼 있어 리뷰 결과를 구조화된 산출물로 저장하기 유리하다. citeturn14view0turn14view1  
- Verify(선택지): 가장 위험이 낮은 MVP는 “검증은 LLM이 아니라 **고정된 커맨드 세트**(lint/test/typecheck 등)를 state에 기록하고, orchestrator가 실행·기록”하는 방식이다. Codex 장기 실행 사례도 milestone마다 검증 커맨드를 실행하고 실패를 수리하는 루프를 강조한다. citeturn11view0

### “persistent worker” vs “one-shot reviewer” 추천 구분

- **persistent(또는 resume 가능한 세션)로 둘 것**
  - Implement worker: `codex exec`를 “하나의 세션”으로 보고 `resume`을 적극 사용(또는 tmux로 interactive Codex 세션을 유지). `codex exec` 자체가 resume를 공식 지원한다. citeturn17view0  
  - “상호작용이 필요한 도구 승인/디버거/TUI 앱”은 tmux의 가치가 커진다(이때만 PTY/tmux가 주역). oh-my-opencode는 interactive_bash에서 tmux send-keys/capture-pane을 예시로 든다. citeturn6view2  

- **one-shot으로 둘 것**
  - Review: diff/로그/테스트 결과를 넣고 “버딕트 + 근거 + 수정 우선순위”만 뽑는 식이면 대개 one-shot 충분. Claude는 `claude -p`가 “query then exit”로 문서화돼 있고, output-format json로 자동 파싱이 가능하다. citeturn15view0turn9view1  
  - Gemini: headless JSON/JSONL 출력이 가능하므로 “결과물 생성기”로 one-shot 사용이 깔끔하다. citeturn14view0turn14view1  

### 상태 파일로 반드시 저장할 것

- `workflow_state.json`: 현재 phase, 활성 계획 파일, 태스크 진행률, 관련 세션 ID(가능하면 Codex/Claude/Gemini 각각), 마지막 업데이트 시각.
- `task/*.json`: 각 태스크의 owner(impl/reviewer), 상태(pending/in_progress/completed/failed), 의존성(blockedBy), 재시도 횟수, 산출물 링크. (oh-my-opencode가 Tasks를 JSON 파일로 저장한다는 점이 직접적 근거가 된다.) citeturn6view2  
- `review artifact`: Claude/Gemini 출력 원문(JSON) + 정규화된 verdict(md/json).  
- `verification result`: 실행한 커맨드, 종료코드, 요약 로그, 실패 원인 분류.

### TUI에 먼저 넣을 것

TUI는 “작업 수행”이 아니라 “상태 관제”에 집중해야 한다. oh-my-opencode-dashboard가 “read-only로 진행/신호만 보여주고, 프롬프트/도구 출력 원문은 렌더링하지 않는다”는 목표를 명시한 것이 좋은 방향성이다. citeturn1view4

MVP TUI에서 실용적인 화면은 다음 6개로 충분하다(당신이 제시한 항목을 MVP용으로 더 좁힘).

- 현재 phase/mode (plan/implement/review/verify/fix) + “boulder loop” 반복 횟수  
- active task(1개) + blockedBy/next  
- worker status: 실행 중/idle/승인 대기/에러(최근 이벤트 3~10개)  
- review verdict: Claude/Gemini 각각 verdict + 합성 verdict  
- verification 결과: 마지막 실행 커맨드/exit code/요약  
- mailbox/events: “다음에 워커가 읽어야 할 지시문(to_implement/to_review)”과 이벤트 로그 tail

image_group{"layout":"carousel","aspect_ratio":"16:9","query":["terminal tui dashboard ncurses","tmux multi pane dashboard","cli orchestration dashboard terminal ui","terminal hud status panel"],"num_per_query":1}

### 나중으로 미룰 것

- tmux send-keys를 “주 수단”으로 삼는 자동화(특히 프롬프트 입력/승인 버튼 조작): 가능은 하지만 유지보수 비용이 크다. 대신 headless JSON 기반 통합을 먼저 완성하는 것이 좋다. (Gemini/Claude/Codex 모두 headless/구조화 출력 수단이 문서화돼 있다.) citeturn14view0turn15view0turn17view0  
- “모든 승인 흐름을 wrapper가 대체”: Codex는 sandbox/approval 정책이 복합적이며 non-interactive에서 승인 처리가 제한될 수 있다. citeturn17view1turn11view1 MVP에서는 “승인 필요 시 사람에게 넘어가도록 표시”하는 수준이 더 안전하다.

### “직접 wrapper runtime” vs “기존 런타임 위에 얹기” 판단

- **지금 단계(MVP)**에서는 “기존 런타임 위에 얹기”가 매력적으로 보이지만, oh-my-opencode는 기본 플랫폼이 OpenCode이고, 당신의 핵심 목표는 Codex/Claude/Gemini 각각의 CLI를 동급 워커로 다루는 것이다. 오히려 MVP에서 중요한 것은 “세 CLI를 같은 상태 모델로 묶어내는 최소 제어면(control surface)”이며, 이는 headless JSON 통합으로 빠르게 검증 가능하다. citeturn17view0turn15view0turn14view0  
- 다만 Codex만큼은 **entity["company","OpenAI","ai company"]가 Codex SDK를 ‘non-interactive mode보다 더 포괄적이고 유연한 제어 방식’**으로 제시한다. wrapper를 만들되 Codex 쪽 연결은 SDK로 가면 tmux/PTY 리스크를 크게 줄일 수도 있다. citeturn18view0  
- Claude Code는 entity["company","Anthropic","ai company"] 문서에서 `claude -p`(Agent SDK 기반)와 `--output-format`/JSON Schema 등 “자동화 친화적 CLI 계약”이 이미 잘 갖춰져 있다. citeturn9view1turn15view0  
- Gemini CLI는 entity["company","Google","technology company"] 개발자 문서에서 ReAct 루프 + MCP 기반 “에이전트 CLI”로 설명되며, headless/JSON 출력도 문서화돼 있다. citeturn10view0turn14view0  

결론적으로: **런타임을 ‘처음부터’ 만들되, 각 CLI는 가능한 한 공식 headless/structured output 경로로 붙이고, tmux는 ‘사람이 봐야 하는 작업’에만 점진적으로 도입**하는 것이 지금 단계에 가장 적절하다.

## E. MVP 구현 순서

MVP 목표는 “완전체 orchestrator”가 아니라 “가장 위험한 가설(세션 재개·상태 일관성·트리거 안정성)을 빠르게 검증”하는 것이다. 다음 순서가 리스크 감소 속도가 가장 빠르다.

첫 단계로, orchestrator를 “파일 기반 상태 머신 + 이벤트 로그”로만 만든다. oh-my-opencode가 `/start-work`에서 `.sisyphus/boulder.json` 유무로 INIT/RESUME를 나누는 것처럼, 당신도 `workflow_state.json`을 “단 하나의 진실(source of truth)”로 삼고 재개 로직부터 고정한다. citeturn5view0

둘째 단계로, Codex implement 워커를 **`codex exec --json` + `--output-schema` + `resume --last`** 조합으로 붙인다. `codex exec`는 progress를 `stderr`, 최종을 `stdout`로 분리해 파이프라인이 쉽고, JSONL 이벤트를 공식으로 제공하며, resume까지 문서화되어 있다. citeturn17view0

셋째 단계로, Claude/Gemini 리뷰를 one-shot으로 붙인다. Claude는 `claude -p`와 JSON/stream-json 출력이 공식이고, 세션 resume(`-r`)도 가능하다. citeturn15view0turn9view1 Gemini도 `-p/--prompt`와 `--output-format json`이 문서화돼 있어 리뷰 산출물을 자동 수집하기 쉬운 편이다. citeturn14view1turn14view0

넷째 단계로, verification을 “고정 커맨드 실행 + 결과 저장”으로 붙인다. 이때 LLM은 “검증 결과 요약”만 하고, 사실(assertion)은 커맨드 exit code/log로 남긴다. Codex 장기 실행 사례가 milestone마다 테스트/린트 등을 실행하고 실패를 복구하는 루프를 강조한 것과 같은 방향이다. citeturn11view0

다섯째 단계로, TUI를 연결한다. TUI는 단지 `workflow_state.json`과 `events/eventlog.jsonl`을 tail하여 보여주고, “다음 액션”을 트리거(예: ‘리뷰 요청’, ‘재시도’, ‘중지’)하는 버튼/키만 제공한다. oh-my-opencode-dashboard가 “상태 파일/DB를 읽어 진행을 보여주는 read-only 관제판” 목표를 가진 점이 직접적 레퍼런스다. citeturn1view4

이후에(여섯째 이후), tmux/PTY 기반 persistent worker(진짜 인터랙티브 세션 유지)를 붙인다. 이건 “자동화”가 아니라 “관제 가능한 인간-개입 루프”를 위해서다. oh-my-opencode가 tmux subcommand(send-keys/capture-pane)를 예시로 들고, OMX가 tmux 팀/HUD를 운영 표면으로 두는 것이 그 근거다. citeturn6view2turn12view2

## F. 리스크와 오픈 질문

당신이 미리 지정한 실패 포인트를 기준으로, 실제로 어디가 “기술적으로 터질 가능성이 큰지”를 사례/공식 문서 관점에서 정리한다.

**worker trigger 실패(특히 키 주입 기반)**  
tmux send-keys/엔터 주입은 가능하지만, CLI UI 변화·프롬프트 상태·승인 다이얼로그·포커스 문제에 취약하다. 그래서 멀티에이전트/오케스트레이션 문서들은 점점 “상태 기반 API/구조화 출력”을 강화한다(예: OMX의 Team CLI API 강조, Codex/Claude/Gemini의 JSON 출력). citeturn12view2turn17view0turn15view0turn14view0  

**세션 resume 실패(세션 지속성의 불확실성)**  
- Codex는 `codex exec resume`로 비대화형 세션을 이어갈 수 있다고 문서화한다. citeturn17view0 하지만 `--ephemeral`을 쓰면 rollout 파일을 저장하지 않으므로, resume 전략과 충돌할 수 있다. citeturn17view0  
- Gemini는 `/resume`(세션 브라우저/체크포인트) 같은 내장 세션 관리 커맨드가 문서화돼 있지만, “프로젝트 디렉토리 스코프” 같은 제약이 있다(다른 프로젝트에서 저장한 세션은 보이지 않는다는 식의 제약이 명시되어 있다). citeturn14view2  
- Claude는 `-r`로 세션 ID/이름 기반 재개가 가능하다. citeturn15view0  

따라서 wrapper는 “세션 기능이 실패해도” **상태 파일(Plan/Tasks/Artifacts)만으로 재생성 가능한 구조**를 필수로 해야 한다(세션은 캐시, state는 소스). Codex도 장기 실행의 핵심을 durable project memory로 못 박는다. citeturn11view0

**로그/상태 불일치**  
Codex `--json`은 이벤트 단위 기록을 공식 제공하며, headless에서 스키마 출력도 지원한다. citeturn17view0 Claude/Gemini도 JSON/stream-json 출력이 있으므로, wrapper는 “LLM 텍스트를 파싱”하기보다 “공식 이벤트/필드”를 저장해 불일치를 줄일 수 있다. citeturn15view0turn14view0

**review loop 과잉 비용**  
Codex subagents 문서는 “각 subagent가 자체 모델/도구 작업을 수행하므로 토큰 비용이 늘어난다”는 점을 명확히 한다. citeturn11view1 리뷰도 마찬가지로, Claude+Gemini 2중 리뷰를 기본값으로 두면 비용이 쉽게 폭증한다. 따라서 MVP에서는 “조건부 리뷰”가 필요하다(예: 검증 실패 시에만 2중 리뷰, 또는 위험도 높을 때만 2중 리뷰). 이 자체는 추론이지만, 비용 상승 메커니즘(서브에이전트/멀티 워커는 비용↑)은 문서 근거가 있다. citeturn11view1

**CLI 설정 충돌 / 홈 디렉토리 충돌**  
- Codex는 `CODEX_HOME`로 글로벌 설정/인스트럭션 파일을 분리할 수 있고, 인증 토큰 파일(`~/.codex/auth.json`)을 민감 정보로 취급해야 한다고 명시한다. citeturn11view2turn17view0 이는 wrapper가 “별도 runtime home”을 두는 설계가 실질적 의미를 갖는다는 뜻이다(특히 여러 워커를 서로 다른 프로파일로 분리할 때).  
- Gemini는 settings.json이 시스템/유저/프로젝트 계층으로 적용되고, 시스템 설정 파일 경로를 환경변수로 바꿀 수 있는 구조를 문서화한다. citeturn14view1turn10view2  
- Claude는 `--settings`, `--setting-sources` 등 설정 로딩을 제어하는 플래그가 존재한다. citeturn15view0  

즉 wrapper는 각 워커 실행 시 “환경 변수/설정 경로/작업 디렉토리(workspace)”를 명시적으로 고정해야 충돌을 줄일 수 있다.

**인증/OAuth 재구현 필요 여부**  
MVP에서는 재구현하지 않는 편이 현실적이다. Codex는 CLI 인증 파일을 민감정보로 취급하라고 직접 언급하며, CI에서의 auth 시딩/유지까지 가이드한다. citeturn17view0 Gemini/Claude도 각각 `auth login` 또는 `/auth` 같은 내장 인증 플로우를 제공하므로, wrapper는 “이미 로그인된 CLI를 subprocess로 실행”하는 방식으로 시작하는 것이 구현 난이도가 훨씬 낮다. citeturn15view0turn14view2

**tmux/PTY 제어 불안정성**  
tmux는 “지속 터미널”로는 훌륭하지만, 자동화 제어면으로 쓰면 불안정해질 수 있다. 그래서 장기적으로는 “tmux는 관측/인간개입”, “자동화는 headless JSON”으로 분리하는 것이 안전하다. 이 결론은 여러 도구가 headless 구조화 출력을 공식 제공한다는 점에서 강하게 뒷받침된다. citeturn17view0turn15view0turn14view0

## G. 바로 검증할 실험 3~5개

아래 실험은 “이번 주말에 바로 해볼 수 있고”, 실패하면 MVP 방향을 빠르게 바꿀 수 있는 것들이다(각 실험은 1~2시간 단위로 쪼개기 쉬움).

첫째, **Codex implement worker의 ‘resume + JSONL’ 실험**.  
목표: `codex exec --json`으로 이벤트 로그를 저장하고, `codex exec resume --last`로 동일 작업을 이어갈 때 “state plane만 보고도 안정적으로 이어지는지” 확인. Codex는 `codex exec`의 JSONL 이벤트 타입과 resume 방식을 문서화한다. citeturn17view0

둘째, **Claude one-shot 리뷰의 구조화 출력 실험**.  
목표: diff/테스트 결과를 stdin 또는 파일로 넣고 `claude -p --output-format json`으로 “버딕트/근거/수정제안”을 JSON으로 안정적으로 받는지 검증. Claude는 headless 실행과 output-format을 공식 지원한다. citeturn9view1turn15view0

셋째, **Gemini one-shot 리뷰(또는 자문) JSON 출력 실험**.  
목표: `gemini -p ... --output-format json` 또는 streaming JSON으로 결과를 파싱 가능한 형태로 받는지 확인(그리고 “도구 사용이 필요한 요청”에서 headless가 어떻게 동작하는지 관찰). Gemini CLI는 `-p/--prompt`와 `--output-format`을 문서화하고, headless JSON/JSONL 이벤트를 정의한다. citeturn14view0turn14view1

넷째, **Workflow state 모델 최소형 실험**.  
목표: `workflow_state.json` + `tasks/*.json` + `artifacts/`만으로 “plan→implement→review→verify” 한 사이클을 재현 가능한지 검증. oh-my-opencode는 `.sisyphus/boulder.json`과 `.sisyphus/tasks`(JSON 파일 저장)로 세션을 넘어 진행이 이어지는 구조를 문서로 제시한다. citeturn5view0turn6view2

다섯째, **인증/설정 충돌 분리 실험(프로파일 격리)**.  
목표: Codex는 `CODEX_HOME`을 프로젝트별로 분리하고, Gemini는 프로젝트 `.gemini/settings.json`을 사용하며, Claude는 `--settings`로 별도 설정을 주입했을 때, 세 CLI가 동시에 돌아도 “서로의 설정/세션이 섞이지 않는지” 확인. Codex의 instruction discovery/`CODEX_HOME` 개념과 Gemini의 설정 계층이 이를 정당화한다. citeturn11view2turn14view1turn15view0