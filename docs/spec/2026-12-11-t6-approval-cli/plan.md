# T6 승인 멈춤·재개와 터미널 실행

> 비서가 후보 추가와 출발 알림 등록에서 멈추고, 부모의 버튼 입력으로 그 자리부터 이어 간다. `cli.py`로 텔레그램의 모든 입력을 터미널에서 내고, 실행마다 `runs/`에 사람이 읽는 기록을 남긴다.

---

## 1. Context

### 배경

- T5는 읽기 도구, 판단 형식, 코드 검사, `run_agent()`까지 만들었다.
- T6은 쓰기 도구 다섯 개를 더한다(Dec-5). 후보 추가와 출발 알림 등록은 승인이 필요하다.
- 비서는 승인 도구를 부른 자리에서 멈춘다. 멈춘 지점은 SQLite 파일에 저장되고, 버튼 입력으로 그 자리부터 이어 간다(Dec-1).
- 여러 곳을 한 번에 물으면 장소마다 따로 멈춘다. 답한 곳은 바로 실행되고, 답 없는 곳은 계속 기다린다(Dec-2, Dec-3).
- 승인 질문을 부모에게 보이기 전에 코드가 검사한다(Dec-7).
- 다녀온 곳은 30일 동안 추천·질문하지 않는다(Dec-6). 이 규칙은 이번 작업에서 spec에 더했다.
- `cli.py`는 입력을 읽고 결과를 출력만 한다. 규칙은 `Assistant`가 맡는다(Dec-13). 텔레그램(T7)도 같은 `Assistant`를 쓴다.

### 외부 제약

- `HumanInTheLoopMiddleware(interrupt_on, interrupt_mode="per_call")`는 도구 호출마다 따로 멈춘다. 멈춘 결과 상태의 `__interrupt__`에 `Interrupt(id, value)`가 장소 수만큼 들어 있다.
- `Interrupt.value`는 `{"type": "tool_approval", "tool_call_id", "name", "args", "description"}`다.
- 재개는 `agent.invoke(Command(resume={interrupt_id: {"type": "approve"}}), config)`다. 거절은 `{"type": "reject", "message": "..."}`다. 거절하면 도구 본문은 돌지 않고 그 문장이 도구 결과가 된다.
- 멈춘 호출 하나만 재개하면 그 도구만 실행되고 나머지는 계속 멈춰 있다. 직접 확인했다.
- `create_deep_agent(interrupt_on=...)`은 묶음 방식만 쓴다. 그래서 `middleware`에 승인 미들웨어를 직접 넣는다(Dec-3).
- 멈춘 지점 저장에는 `langgraph-checkpoint-sqlite`의 `SqliteSaver`가 필요하다. 지금은 설치되어 있지 않다.
- `config = {"configurable": {"thread_id": ...}}`가 실행 하나를 가리킨다. 같은 실행 ID로 `agent.get_state(config)`를 부르면 저장된 상태를 읽는다.
- `ModelCallLimitMiddleware`의 상한은 `invoke` 한 번마다 센다. 재개도 한 번의 실행이다.
- 저장소는 공개 저장소다. `runs/` 파일과 모델 응답 기록에 키가 들어가면 안 된다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 후보 추가와 출발 알림 등록은 부모가 승인한 뒤에만 실행된다 | 대회의 외부 행동 전 승인 요건을 어기고 부모의 신뢰를 잃는다 | `[문서]` |
| 후보 질문은 다음 주중 탐색 예정 시각에 만료된다. 만료 뒤 누른 버튼은 실행되지 않는다. 답을 기다리는 동안 같은 장소를 다시 묻지 않는다 | 재촉하면 부모가 알림을 끈다 | `[문서]` |
| 출발 알림 승인은 출발 시각이 지난 뒤 눌리면 실행하지 않고 "이미 지난 시각"이라고 알린다 | 지난 시각의 알림이 등록된다 | `[문서]` |
| 여러 곳을 한 번에 물으면 답한 곳만 바로 실행한다. 답 없는 곳은 만료 뒤 다음 탐색에서 다시 물을 수 있다 | 부모가 누른 승인이 버려진다 | `[사용자확인]` |
| "이번엔 패스"는 다음 탐색 예정 시각까지, "다시 보지 않기"는 영원히 그 장소를 빼고, 거절 내용을 기억에 문장으로 남긴다 | 비서가 기억하지 못한다는 인상을 준다 | `[문서]` |
| 다녀온 장소는 다녀온 시각부터 30일 동안 추천·질문하지 않는다. 부모가 다녀왔다고 말했을 때와 출발 알림을 보냈을 때를 다녀온 것으로 본다. "다시 보지 않기" 장소는 30일이 지나도 돌아오지 않는다 | 같은 곳을 바로 다시 추천해 같은 말을 반복한다 | `[사용자확인]` |
| 부모에게 보이는 추천과 질문은 코드가 도메인 규칙으로 검사한 뒤에만 보인다 | 프롬프트만으로는 모델이 규칙을 어긴다 | `[문서]` |
| 가족 프로필이 없거나 알림이 꺼져 있으면 예약 실행을 하지 않는다 | 받지 않겠다고 한 메시지를 보낸다 | `[문서]` |
| 프로그램을 껐다 켜도 멈춘 지점부터 이어진다 | 승인이 사라진다 | `[문서]` |
| 실행 단계마다 `runs/`에 입력, 도구 호출과 결과, 모델 판단, 코드 검사 결과, 승인, 최종 행동, 토큰 수가 사람이 읽는 파일로 남는다 | 통제·추적 요건과 "실행 기록 5건 이상"을 채울 수 없다 | `[문서]` |
| 추천을 승인했는데 출발 알림이 등록되지 않으면 그 단계는 미완료로 기록된다 | 했다고 말하고 하지 않은 실행이 완료로 보인다 | `[문서]` |

### 기존 패턴

- 도메인 규칙은 `airang/domain.py`의 엔티티 메서드에 있다. `ApprovalRequest.approve()`·`reject()`가 만료와 중복 답을 막는다.
- `Candidate.add(approval)`과 `Reminder.schedule(approval)`은 승인된 같은 종류·같은 장소의 요청만 받는다(`ensure_approved_for`).
- 저장은 `airang/store.py`의 `Store`가 한다. 새 테이블은 `SCHEMA`의 `CREATE TABLE IF NOT EXISTS`에 더한다.
- 판단 검사는 `review_judgement(judgement, ReviewContext)`를 다시 쓴다.
- 도구는 `build_tools(deps, now, log)` 안의 `@tool` 함수다. 시각 인자는 `YYYY-MM-DD HH:MM` 문자열이고, 형식이 틀리면 `TIME_FORMAT_ERROR`를 돌려준다.
- 모델은 `RecordedChatModel(mode, folder, inner)`로 감싼다.
- 테스트는 `tests/test_agent.py`의 `FakeChatModel`처럼 정해진 `AIMessage`를 순서대로 돌려주는 가짜 모델을 쓴다.

### 기존 코드의 함정

#### 함정 1. 모델 응답 기록 순번이 재개할 때 1부터 다시 시작한다

**현재 코드**
- `airang/assistant/model.py` `RecordedChatModel._generate()` — `self.calls`로 `{순번:03d}.json`을 정한다

**왜 문제인가** — 재개는 새 모델 객체를 만들기 때문에 첫 단계의 `001.json`을 덮어쓴다.

**→ 신규는** — 단계마다 폴더를 나눈다. 폴더는 `fixtures/llm/{실행 ID}/start/`와 `fixtures/llm/{실행 ID}/answer-{승인 요청 번호}/`다(Dec-10).

**기존 코드** — `RecordedChatModel`은 그대로 둔다. 폴더를 정하는 쪽이 단계를 나눈다(Dec-10).

#### 함정 2. 실행 기록기는 재개하면 비어 있다

**현재 코드**
- `airang/assistant/agent.py` `run_agent()` — 실행마다 새 `ToolLog()`를 만들고 코드 검사에 넘긴다

**왜 문제인가** — 재개한 단계에는 멈추기 전에 받은 혼잡도가 없어서 맞는 근거까지 지워진다.

**→ 신규는** — `Assistant`의 검사는 `ToolLog.from_messages(state["messages"])`로 만든 기록을 쓴다(Dec-11).

**기존 코드** — `run_agent()`는 재개가 없으므로 그대로 둔다.

#### 함정 3. 승인 도구가 승인 요청을 찾을 길이 없다

**현재 코드**
- `airang/domain.py` `Candidate.add(approval)`, `Reminder.schedule(approval)` — 승인된 `ApprovalRequest`를 인자로 받는다
- `airang/store.py` — 승인 요청은 번호로만 읽는다(`get_approval`)

**왜 문제인가** — 도구 인자에는 승인 요청 번호가 없다.

**→ 신규는** — `Store.find_approved(kind, target)`이 같은 종류·같은 장소 키의 승인된 요청 중 가장 최근 것을 돌려준다. 도구는 그 요청을 도메인 메서드에 넘긴다(Dec-9).

**기존 코드** — 도메인 메서드는 그대로 둔다(Dec-9).

---

## 2. Scope

**In**
- 쓰기 도구 다섯 개: `propose_candidate`(승인), `schedule_departure`(승인), `save_memory`, `mark_weekend_busy`, `mark_visited`
- 승인 멈춤·재개, 질문 전 코드 검사, 거절 효과, 만료, 미완료 검사, 출발 알림 출력
- 다녀온 곳 30일 규칙
- `runs/` 실행 기록 파일
- `cli.py` 하위 명령 일곱 개
- 프롬프트에 쓰기 도구 사용 기준 추가

**Out**
- 대화로 프로필 수정 — T7이다(Dec-5) → 7-1
- 휴관 제외, 출발 알림 직전 재확인과 정정 알림 — T8이다(Dec-5) → 7-2
- 대화로 예약 시각 변경과 알림 끄고 켜기 — T9다(Dec-5) → 7-3
- 시나리오 파일 재생 — T10이다 → 7-4
- 쓰기 도구가 병렬로 불릴 때 저장소 잠금 — 부모 한 사람이 쓰는 규모라 미룬다 → 7-5

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | Tidy First: 비서 생성 떼어 내기 | 동작 변경 없음. 기존 `tests/test_agent.py` 통과 | done |
| 2 | 도메인과 저장소 | 4-1~4-4 통과 | done |
| 3 | 쓰기 도구와 기록 복원 | 4-5~4-7 통과 | done |
| 4 | 승인 멈춤·재개 | 4-8~4-16 통과 | done |
| 5 | 실행 기록 파일 | 4-17 통과 | done |
| 6 | 터미널 입력기 | 4-18~4-20 통과 | done |

### Phase 1. Tidy First: 비서 생성 떼어 내기

Dec-14가 정한 구조다.

| 항목 | 내용 |
|------|------|
| 막는 지점 | `airang/assistant/agent.py` `run_agent()` 안에서만 `create_deep_agent`를 부른다 |
| 정비 | Extract Function. `build_agent(model, deps, now, log)`로 떼어 낸다 |
| 본 작업에서 추가할 것 | `build_agent`에 `checkpointer`와 `approval` 인자를 더한다(4-8) |
| 안전망 | `tests/test_agent.py` 전체 |

```python
def build_agent(model: BaseChatModel, deps: AssistantDeps, now: datetime, log: ToolLog):
    return create_deep_agent(
        model=model,
        tools=build_tools(deps, now, log),
        system_prompt=SYSTEM_PROMPT,
        response_format=ToolStrategy(Judgement),
        middleware=[ModelCallLimitMiddleware(run_limit=deps.settings.max_model_calls, exit_behavior="end")],
    )


def run_agent(message: str, now: datetime, deps: AssistantDeps, model: BaseChatModel) -> RunResult:
    now = require_kst(now)
    log = ToolLog()
    agent = build_agent(model, deps, now, log)
    ...  # 나머지는 그대로
```

### Phase 2. 도메인과 저장소

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/domain.py` | `Answer`, `WrongAnswerError`, `VISIT_BLOCK`, `Candidate.mark_visited()` |
| `airang/store.py` | `PausedCall`, `paused_calls` 테이블, `save_paused_call()`, `get_paused_call()`, `list_open_questions()`, `find_approved()` |
| `tests/test_domain.py` | 4-1, 4-2를 더한다 |
| `tests/test_store.py` | 4-3, 4-4를 더한다 |

**비즈니스 로직**
- `Answer.fits(kind)`: [추가]는 후보 질문에만, [등록]은 출발 알림 질문에만 맞는다. [이번엔 패스]와 [다시 보지 않기]는 둘 다에 맞는다.
- `Candidate.mark_visited(at)`: 패스 기한을 `at + 30일`로 늘린다. 이미 더 늦은 기한이 있으면 그대로 둔다. 상태는 바꾸지 않는다. "다시 보지 않기" 장소는 계속 빠진다.
- `Store.list_open_questions(now)`: 멈춘 호출이 있는 승인 요청 중 `is_pending(now)`인 것만 번호 순서로 돌려준다.
- `Store.find_approved(kind, target)`: 상태가 승인인 같은 종류·같은 장소 키의 요청 중 번호가 가장 큰 것을 돌려준다. 없으면 `None`이다.

**코드 스니핏**

```python
# airang/domain.py
VISIT_BLOCK = timedelta(days=30)


class WrongAnswerError(DomainError): ...


class Answer(StrEnum):
    ADD = "추가"
    REGISTER = "등록"
    PASS = "이번엔 패스"
    NEVER = "다시 보지 않기"

    def fits(self, kind: ApprovalKind) -> bool:
        if self == Answer.ADD:
            return kind == ApprovalKind.CANDIDATE_ADD
        if self == Answer.REGISTER:
            return kind == ApprovalKind.DEPARTURE
        return True

    @property
    def approves(self) -> bool:
        return self in (Answer.ADD, Answer.REGISTER)


class Candidate:
    def mark_visited(self, at: datetime) -> None:
        # 다녀온 곳은 30일 동안 빠진다. 더 늦은 패스 기한은 줄이지 않는다
        until = require_kst(at) + VISIT_BLOCK
        if self.passed_until is None or self.passed_until < until:
            self.passed_until = until
```

```python
# airang/store.py
# SCHEMA에 추가
# CREATE TABLE IF NOT EXISTS paused_calls (
#     approval_id INTEGER PRIMARY KEY, thread_id TEXT NOT NULL, interrupt_id TEXT NOT NULL,
#     place_name TEXT NOT NULL, message TEXT NOT NULL
# );

@dataclass(frozen=True)
class PausedCall:
    approval_id: int
    thread_id: str
    interrupt_id: str
    place_name: str
    message: str


class Store:
    def save_paused_call(self, call: PausedCall) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO paused_calls (approval_id, thread_id, interrupt_id, place_name, message) "
            "VALUES (?, ?, ?, ?, ?)",
            (call.approval_id, call.thread_id, call.interrupt_id, call.place_name, call.message),
        )
        self._conn.commit()

    def get_paused_call(self, approval_id: int) -> PausedCall | None:
        row = self._conn.execute("SELECT * FROM paused_calls WHERE approval_id = ?", (approval_id,)).fetchone()
        return PausedCall(**dict(row)) if row else None

    def list_open_questions(self, now: datetime) -> list[tuple[ApprovalRequest, PausedCall]]:
        rows = self._conn.execute(
            "SELECT a.*, p.thread_id, p.interrupt_id, p.place_name, p.message FROM approvals a "
            "JOIN paused_calls p ON p.approval_id = a.id ORDER BY a.id"
        ).fetchall()
        pairs = [(self._to_approval(it), PausedCall(it["id"], it["thread_id"], it["interrupt_id"],
                                                    it["place_name"], it["message"])) for it in rows]
        return [it for it in pairs if it[0].is_pending(now)]

    def find_approved(self, kind: ApprovalKind, target: str) -> ApprovalRequest | None:
        row = self._conn.execute(
            "SELECT * FROM approvals WHERE kind = ? AND target = ? AND status = ? ORDER BY id DESC LIMIT 1",
            (kind.value, target, ApprovalStatus.APPROVED.value),
        ).fetchone()
        return self._to_approval(row) if row else None
```

### Phase 3. 쓰기 도구와 기록 복원

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/tools.py` | 쓰기 도구 다섯 개, `APPROVAL_TOOLS`, `NOT_APPROVED`, `ToolLog.from_messages()` |
| `airang/assistant/prompt.py` | 쓰기 도구 사용 기준을 더하고 "아직 할 수 없다" 문장을 지운다 |
| `tests/test_assistant_tools.py` | 4-5~4-7을 더한다 |

**비즈니스 로직**
- 승인 도구 두 개는 승인 미들웨어가 승인한 뒤에만 본문이 돈다. 본문은 `find_approved()`로 승인된 요청을 찾고, 없으면 `NOT_APPROVED`를 돌려주고 아무것도 바꾸지 않는다.
- `propose_candidate(place_name, source, message)`: 승인된 요청으로 `Candidate.add()`를 부르고 저장한다. `message`는 부모에게 보일 질문 문장이다.
- `schedule_departure(place_name, arrival, departure_at, message, evidence)`: 승인된 요청으로 `Reminder.schedule()`을 부르고 저장한다. `arrival`·`departure_at`은 `YYYY-MM-DD HH:MM`이다.
- `save_memory(text)`: `Store.add_memory(text, now)`.
- `mark_weekend_busy(day)`: `day`가 든 주말의 토요일을 바쁜 주말로 저장한다.
- `mark_visited(place_name, day)`: 후보가 없으면 출처 "부모"로 만든 뒤 `day` 00:00(서울)부터 30일 동안 뺀다.
- `ToolLog.from_messages(messages)`: 이름이 `check_crowd`인 도구 결과 중 JSON인 것만 `CrowdResult`로 되돌린다. `TIME_FORMAT_ERROR` 같은 문장은 건너뛴다.

**코드 스니핏**

```python
APPROVAL_TOOLS = ("propose_candidate", "schedule_departure")
NOT_APPROVED = "승인되지 않은 요청이라 실행하지 않았습니다"


@dataclass
class ToolLog:
    ...

    @classmethod
    def from_messages(cls, messages) -> "ToolLog":
        log = cls()
        for it in messages:
            if isinstance(it, ToolMessage) and it.name == "check_crowd":
                try:
                    data = json.loads(it.content)
                except json.JSONDecodeError:
                    continue
                basis = data.get("basis_time")
                log.crowd.append(CrowdResult(
                    place_name=data["place_name"], status=CrowdStatus(data["status"]),
                    official_name=data.get("official_name"), level=data.get("level"),
                    basis_time=datetime.fromisoformat(basis) if basis else None,
                    similar=tuple(data.get("similar") or ()), reason=data.get("reason")))
        return log


def build_tools(deps, now, log):
    ...

    @tool
    def propose_candidate(place_name: str, source: str, message: str) -> str:
        """장소를 후보에 넣자고 부모에게 묻는다. 부모가 [추가]를 눌러야 추가된다.
        source는 블로그 링크 또는 '부모', message는 부모에게 보일 질문 문장이다."""
        approval = deps.store.find_approved(ApprovalKind.CANDIDATE_ADD, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        candidate = deps.store.get_candidate(place_name)
        candidate.add(approval)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}을 후보에 추가했습니다."

    @tool
    def schedule_departure(place_name: str, arrival: str, departure_at: str, message: str,
                           evidence: list[Evidence]) -> str:
        """장소를 추천하고 출발 알림을 등록하자고 묻는다. 부모가 [등록]을 눌러야 등록된다.
        arrival·departure_at은 'YYYY-MM-DD HH:MM'(서울 시각), message는 부모에게 보일 추천 문장이다."""
        approval = deps.store.find_approved(ApprovalKind.DEPARTURE, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        deps.store.save_reminder(Reminder.schedule(approval))
        return f"{place_name} 출발 알림을 {approval.expires_at:%m-%d %H:%M}에 등록했습니다."

    @tool
    def save_memory(text: str) -> str:
        """부모가 말한 조건이나 취향을 한 문장으로 기억에 남긴다."""
        deps.store.add_memory(text, now)
        return "기억했습니다."

    @tool
    def mark_weekend_busy(day: str) -> str:
        """부모가 그 주말에 다른 일정이 있다고 하면 그 날짜 'YYYY-MM-DD'를 남긴다."""
        try:
            weekend = weekend_of(date.fromisoformat(day))
        except ValueError:
            return DATE_FORMAT_ERROR
        deps.store.mark_weekend_busy(weekend)
        return f"{weekend} 주말은 추천하지 않습니다."

    @tool
    def mark_visited(place_name: str, day: str) -> str:
        """부모가 다녀왔다고 한 장소와 날짜 'YYYY-MM-DD'를 남긴다. 30일 동안 추천하지 않는다."""
        try:
            at = datetime.combine(date.fromisoformat(day), time(0, 0), KST)
        except ValueError:
            return DATE_FORMAT_ERROR
        candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
        candidate.mark_visited(at)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}은 {at + VISIT_BLOCK:%Y-%m-%d}까지 추천하지 않습니다."
```

`DATE_FORMAT_ERROR = "날짜 형식 오류: YYYY-MM-DD로 주세요"`다.

`store.propose()`는 "다시 보지 않기" 장소에 `NeverAgainError`를 낸다. `mark_visited`는 `get_candidate`가 먼저 찾으므로 그 경로를 타지 않는다.

### Phase 4. 승인 멈춤·재개

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `pyproject.toml`, `uv.lock` | `langgraph-checkpoint-sqlite` 추가(Dec-8) |
| `airang/config.py` | `Settings.checkpoint_path`(기본 `airang-checkpoints.db`, `AIRANG_CHECKPOINT_PATH`), `Settings.llm_dir`(기본 `fixtures/llm`, `AIRANG_LLM_DIR`), `Settings.runs_dir`(기본 `runs`, `AIRANG_RUNS_DIR`) |
| `airang/assistant/agent.py` | `build_agent()`에 `checkpointer`, `approval` 인자 추가 |
| `airang/assistant/runner.py` | `Assistant`, `Question`, `StepResult`, `SEARCH_MESSAGE`, `RECOMMEND_MESSAGE`, `EXPIRED_DEPARTURE` |
| `tests/test_runner.py` | 4-8~4-16 |

**비즈니스 로직**

`Assistant.start(message, now, thread_id)`
1. `model_for(thread_id, "start")`로 모델을 만들고 승인 미들웨어와 체크포인터를 붙인 비서를 만든다.
2. 메시지 앞에 "지금: YYYY-MM-DD HH:MM (요일)"을 붙여 실행한다.
3. `_settle()`로 멈춘 호출을 질문으로 바꾸고 결과를 만든다.

`Assistant.answer(approval_id, answer, now)`
1. 승인 요청과 멈춘 호출을 읽는다. 없으면 `KeyError`다.
2. `answer.fits(kind)`가 아니면 `WrongAnswerError`다.
3. 승인이면 `approval.approve(now)`, 거절이면 `approval.reject(now)`다. 만료면 `ApprovalExpiredError`가 그대로 올라간다. 출발 알림 질문의 만료는 `ApprovalExpiredError(EXPIRED_DEPARTURE)`로 바꿔 올린다.
4. 거절이면 후보에 효과를 낸다. "이번엔 패스"는 `pass_until(schedule.next_search_at(now))`, "다시 보지 않기"는 `never_again()`이다. 후보가 없으면 출처 "부모"로 만든다. 기억에 "{장소}은 {버튼}"을 남긴다.
5. 승인 요청을 저장한 뒤 `model_for(thread_id, f"answer-{approval_id}")`로 비서를 만들어 그 멈춘 호출 하나만 재개한다. 승인은 `{"type": "approve"}`, 거절은 `{"type": "reject", "message": f"부모 답: {answer}"}`다.
6. `_settle()`로 결과를 만든다. [등록]이었으면 미완료를 검사한다(Dec-16).

`Assistant._settle(agent, config, state, now, before)`
1. 멈춘 호출 중 아직 질문으로 저장하지 않은 것마다 질문 전 검사를 한다(Dec-7).
   - `propose_candidate`: 후보가 "다시 보지 않기"면 "다시 보지 않기로 한 장소", 답을 기다리는 질문이 있으면 "이미 답을 기다리는 장소", 이미 추가됨이면 "이미 후보인 장소", `is_askable(now)`가 아니면 "지금은 묻지 않는 장소"로 막는다. 통과하면 `store.propose()`와 `ApprovalRequest.for_candidate()`를 만든다.
   - `schedule_departure`: 인자로 `Judgement(action=추천, ...)`를 만들어 `review_judgement()`로 검사한다. 행동이 추천이 아니게 바뀌면 첫 수정 내용으로 막는다. 출발 시각이 지금 이전이면 "출발 시각이 이미 지났습니다"로 막는다. 통과하면 고친 문장으로 `ApprovalRequest.for_departure()`를 만들고 `record_recommendation()`을 남긴다(Dec-15).
   - 통과한 호출은 승인 요청과 `PausedCall`을 저장하고 `Question`으로 만든다.
2. 막힌 호출이 있으면 그 호출들을 `{"type": "reject", "message": f"코드 검사로 묻지 않음: {이유}"}`로 재개하고 1로 돌아간다.
3. 멈춘 호출이 하나도 남지 않았고 `structured_response`가 있으면 `ToolLog.from_messages()`로 만든 기록으로 `review_judgement()`를 부른다.
4. 상한 도달은 T5와 같이 `LIMIT_REACHED`로 남긴다.
5. 이번 단계에서 새로 생긴 메시지는 `before` 개수 뒤의 메시지다.

`Assistant.scheduled(kind, now)`
1. `check_scheduled_run(profile, schedule)`이 막으면 비서를 부르지 않고 `stopped_reason`에 이유를 넣은 결과를 돌려준다. 실행 기록 파일도 남긴다.
2. 아니면 `SEARCH_MESSAGE` 또는 `RECOMMEND_MESSAGE`로 `start()`를 부른다. 실행 ID는 `new_thread_id(now, kind)`다.

`Assistant.due_reminders(now)`
1. 예약된 출발 알림 중 `departure_at <= now`인 것을 보냄으로 바꾸고 저장한다.
2. 그 장소 후보를 `mark_visited(departure_at)`로 30일 동안 뺀다(Dec-6).

`Assistant.new_thread_id(now, kind)`는 `{now:%Y%m%d-%H%M}-{kind}`이고, 체크포인터에 이미 있으면 `-2`, `-3`을 붙인다(Dec-17).

**코드 스니핏**

```python
# airang/assistant/agent.py
def build_agent(model, deps, now, log, *, checkpointer=None, approval: bool = False):
    middleware = [ModelCallLimitMiddleware(run_limit=deps.settings.max_model_calls, exit_behavior="end")]
    if approval:
        middleware.append(HumanInTheLoopMiddleware({name: True for name in APPROVAL_TOOLS},
                                                   interrupt_mode="per_call"))
    return create_deep_agent(model=model, tools=build_tools(deps, now, log), system_prompt=SYSTEM_PROMPT,
                             response_format=ToolStrategy(Judgement), middleware=middleware,
                             checkpointer=checkpointer)
```

```python
# airang/assistant/runner.py
SEARCH_MESSAGE = "주중 탐색 시각입니다. 사는 곳 주변에서 아이와 갈 만한 곳을 찾아 후보로 넣을지 물어봐 주세요."
RECOMMEND_MESSAGE = "토요일 추천 시각입니다. 후보의 도착 시각 혼잡도와 날씨를 보고 추천하거나 보류하거나 침묵해 주세요."
EXPIRED_DEPARTURE = "이미 지난 시각입니다."


@dataclass(frozen=True)
class Question:
    approval_id: int
    kind: ApprovalKind
    place_name: str
    message: str


@dataclass(frozen=True)
class StepResult:
    thread_id: str
    step: str
    judgement: Judgement | None
    corrections: tuple[Correction, ...]
    questions: tuple[Question, ...]
    stopped_reason: str | None
    completed: bool
    incomplete_reason: str | None
    messages: list
    run_file: Path | None


class Assistant:
    def __init__(self, deps: AssistantDeps, checkpointer, model_for: Callable[[str, str], BaseChatModel]):
        self._deps = deps
        self._checkpointer = checkpointer
        self._model_for = model_for

    def start(self, message: str, now: datetime, thread_id: str) -> StepResult:
        now = require_kst(now)
        agent = self._agent(thread_id, "start", now)
        config = {"configurable": {"thread_id": thread_id}}
        text = f"지금: {now:%Y-%m-%d %H:%M} ({WEEKDAYS[now.weekday()]})\n{message}"
        state = agent.invoke({"messages": [{"role": "user", "content": text}]}, config)
        return self._settle(agent, config, state, now, before=0, step="start", input_text=message)

    def answer(self, approval_id: int, answer: Answer, now: datetime) -> StepResult:
        now = require_kst(now)
        store = self._deps.store
        approval = store.get_approval(approval_id)
        paused = store.get_paused_call(approval_id)
        if approval is None or paused is None:
            raise KeyError(f"없는 질문입니다: {approval_id}")
        if not answer.fits(approval.kind):
            raise WrongAnswerError(f"{approval.kind} 질문에는 [{answer}]를 누를 수 없습니다.")
        try:
            approval.approve(now) if answer.approves else approval.reject(now)
        except ApprovalExpiredError:
            if approval.kind == ApprovalKind.DEPARTURE:
                raise ApprovalExpiredError(EXPIRED_DEPARTURE)
            raise
        store.save_approval(approval)
        if not answer.approves:
            self._apply_rejection(paused.place_name, answer, now)
        step = f"answer-{approval_id}"
        agent = self._agent(paused.thread_id, step, now)
        config = {"configurable": {"thread_id": paused.thread_id}}
        before = len(agent.get_state(config).values["messages"])
        decision = {"type": "approve"} if answer.approves else {"type": "reject", "message": f"부모 답: {answer}"}
        state = agent.invoke(Command(resume={paused.interrupt_id: decision}), config)
        result = self._settle(agent, config, state, now, before=before, step=step, input_text=f"[{answer}] {paused.place_name}")
        if answer == Answer.REGISTER and not self._reminder_saved(approval):
            result = replace(result, completed=False, incomplete_reason="추천을 승인했는데 출발 알림이 등록되지 않았습니다.")
        return result

    def _apply_rejection(self, place_name: str, answer: Answer, now: datetime) -> None:
        store = self._deps.store
        candidate = store.get_candidate(place_name) or store.propose(place_name, "부모")
        if answer == Answer.PASS:
            candidate.pass_until(store.get_schedule().next_search_at(now))
        else:
            candidate.never_again()
        store.save_candidate(candidate)
        store.add_memory(f"{candidate.name}은 {answer}", now)

    def _reminder_saved(self, approval: ApprovalRequest) -> bool:
        return any(it.place_key == approval.target and it.departure_at == approval.expires_at
                   for it in self._deps.store.list_scheduled_reminders())

    def due_reminders(self, now: datetime) -> list[Reminder]:
        now = require_kst(now)
        store = self._deps.store
        due = [it for it in store.list_scheduled_reminders() if it.departure_at <= now]
        for it in due:
            it.mark_sent()
            store.save_reminder(it)
            candidate = store.get_candidate(it.place_key)
            if candidate is not None:
                candidate.mark_visited(it.departure_at)
                store.save_candidate(candidate)
        return due
```

`_settle()`, `_check_question()`, `scheduled()`, `new_thread_id()`, `open_questions()`는 위 비즈니스 로직 순서대로 쓴다. `open_questions(now)`는 `store.list_open_questions(now)`를 `Question`으로 바꾼다.

### Phase 5. 실행 기록 파일

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/runlog.py` | `write_run()` |
| `airang/assistant/runner.py` | `_settle()`과 `scheduled()`가 단계마다 `write_run()`을 부르고 `run_file`에 경로를 넣는다 |
| `tests/test_runlog.py` | 4-17 |

**비즈니스 로직**
- 파일 경로는 `{runs_dir}/{thread_id}-{step}.md`다(Dec-12).
- 순서: 제목(실행 ID, 단계), 지금, 입력, 도구 호출과 결과, 모델 판단, 코드 검사, 질문, 최종 행동, 완료 여부, 토큰 수.
- 도구 호출은 이번 단계의 `AIMessage.tool_calls`의 이름과 인자, 도구 결과는 `ToolMessage`의 이름과 내용이다.
- 최종 행동은 질문이 있으면 "승인 대기", 판단이 있으면 그 행동, 멈춘 이유가 있으면 그 이유다.
- 토큰 수는 이번 단계 `AIMessage.usage_metadata["total_tokens"]`의 합이다. 값이 없으면 0으로 센다.
- 도구 결과의 한 줄이 500자를 넘으면 500자로 자르고 "…"를 붙인다.

**코드 스니핏**

```python
def write_run(folder: Path, result: "StepResult", now: datetime, input_text: str) -> Path:
    path = folder / f"{result.thread_id}-{result.step}.md"
    lines = [f"# 실행 {result.thread_id} / {result.step}", "", f"- 지금: {now:%Y-%m-%d %H:%M}",
             f"- 입력: {input_text}", "", "## 도구 호출과 결과", ""]
    tokens = 0
    for it in result.messages:
        if isinstance(it, AIMessage):
            tokens += (it.usage_metadata or {}).get("total_tokens", 0)
            lines += [f"- 호출 `{call['name']}` {json.dumps(call['args'], ensure_ascii=False)}" for call in it.tool_calls]
        elif isinstance(it, ToolMessage):
            lines.append(f"  - 결과 `{it.name}`: {_short(str(it.content))}")
    lines += ["", "## 모델 판단", "", _judgement_text(result.judgement), "", "## 코드 검사", ""]
    lines += [f"- {it.rule}: {it.detail}" for it in result.corrections] or ["- 고친 것 없음"]
    lines += ["", "## 질문", ""]
    lines += [f"- [{it.approval_id}] {it.kind} {it.place_name}: {it.message}" for it in result.questions] or ["- 없음"]
    lines += ["", "## 결과", "", f"- 최종 행동: {_final_action(result)}",
              f"- 완료: {'예' if result.completed else '아니오 — ' + (result.incomplete_reason or '')}",
              f"- 토큰 수: {tokens}"]
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
```

### Phase 6. 터미널 입력기

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/cli.py` | `main(argv, app=None)`, `build_app(settings)`, `ANSWER_WORDS` |
| `tests/test_cli.py` | 4-18~4-20 |

**명령**

| 명령 | 하는 일 |
|------|--------|
| `uv run python -m airang.cli profile --child 2021-05 --child 2023-11 --region "성남시 분당구" --car --preference "실내 좋아함"` | 프로필 저장. `chat_id`는 0 |
| `uv run python -m airang.cli schedule ok` | 기본 예약 시각 저장 |
| `uv run python -m airang.cli schedule change --search "수 20:00" --recommend "토 08:00"` | 바꾼 예약 시각 저장 |
| `uv run python -m airang.cli schedule off` | 알림 끔 저장 |
| `uv run python -m airang.cli message "오늘 서울숲 사람 많아?" --now "2026-12-12 08:00"` | 부모 메시지 실행 |
| `uv run python -m airang.cli run search --now "2026-12-09 20:00"` | 주중 탐색 예약 실행 |
| `uv run python -m airang.cli run recommend --now "2026-12-12 08:00"` | 토요일 추천 예약 실행 |
| `uv run python -m airang.cli answer 3=추가 4=패스 5=다시보지않기 --now "..."` | 질문에 답. 순서대로 하나씩 재개 |
| `uv run python -m airang.cli questions --now "..."` | 답을 기다리는 질문 목록 |
| `uv run python -m airang.cli tick --now "2026-12-12 10:00"` | 출발 시각이 된 출발 알림 출력 |

**비즈니스 로직**
- `--now`가 없으면 서울 현재 시각을 쓴다. 형식은 `YYYY-MM-DD HH:MM`이다.
- `ANSWER_WORDS = {"추가": Answer.ADD, "등록": Answer.REGISTER, "패스": Answer.PASS, "다시보지않기": Answer.NEVER}`.
- `build_app(settings)`는 `Store(settings.db_path)`, `SqliteSaver(sqlite3.connect(settings.checkpoint_path, check_same_thread=False))`, `Recorder`, `load_places()`, `model_for`를 묶는다. `model_for(thread_id, step)`는 `build_model(settings, settings.mode, settings.llm_dir / thread_id / step)`이다.
- 출력은 판단 메시지, 질문 줄 `[질문 3] 서울숲 — {문장} (추가/패스/다시보지않기)`, 멈춘 이유, 미완료 이유, 실행 기록 파일 경로다. 출발 알림은 `[출발 알림] 서울숲 — 12-12 10:20 출발`이다.
- `DomainError`와 `KeyError`는 메시지만 출력하고 종료 코드 1로 끝난다.
- `main()`만 `load_settings()`를 부른다. 테스트는 `app`을 넘겨 설정 파일을 읽지 않는다.

**코드 스니핏**

```python
def main(argv: list[str] | None = None, app: Assistant | None = None) -> int:
    args = _parser().parse_args(argv)
    if app is None:
        app = build_app(load_settings())
    now = parse_arrival(args.now) if getattr(args, "now", None) else datetime.now(KST)
    try:
        return COMMANDS[args.command](app, args, now)
    except (DomainError, KeyError) as error:
        print(error)
        return 1
```

---

## 4. Verification

### 4-1. Phase 1

- [x] `[REGRESSION]` `tests/test_agent.py` 전체 — `build_agent()`를 떼어 낸 뒤에도 그대로 통과한다

### 4-2. Phase 2

#### 버튼

1. [x] `[NEW]` `tests/test_domain.py` — `"[추가]는 후보 질문에만, [등록]은 출발 알림 질문에만 맞고, 거절 버튼 두 개는 둘 다에 맞는다"`
   - [추가] → 후보 질문 참, 출발 알림 질문 거짓
   - [등록] → 출발 알림 질문 참, 후보 질문 거짓
   - [이번엔 패스], [다시 보지 않기] → 둘 다 참

#### 다녀온 곳

2. [x] `[NEW]` `tests/test_domain.py` — `"다녀온 장소는 다녀온 시각부터 30일 동안 추천·질문하지 않고, 그 뒤에는 다시 후보가 된다"`
   - 추가됨 후보, 2026-12-12 10:00 다녀옴 → 2027-01-11 09:59 추천 불가
   - 같은 후보 → 2027-01-11 10:00 추천 가능
   - 제안됨 후보, 같은 조건 → 2027-01-11 09:59 질문 불가, 10:00 질문 가능
   - 패스 기한이 2027-02-01인 후보가 2026-12-12 다녀옴 → 기한 2027-02-01 그대로
   - "다시 보지 않기" 후보가 다녀옴 → 2027-01-11 10:00에도 추천·질문 불가

#### 멈춘 호출 저장

3. [x] `[NEW]` `tests/test_store.py` — `"멈춘 도구 호출을 승인 요청 번호로 저장해 다시 읽고, 열린 질문은 만료 전 대기 요청만 보인다"`
   - 만료 시각 2026-12-16 20:00 후보 질문 → 19:59 목록에 있음, 20:00 목록에 없음
   - 승인이나 거절로 답한 질문 → 목록에 없음
   - 같은 파일로 `Store`를 새로 열어도 같은 멈춘 호출을 읽는다

4. [x] `[NEW]` `tests/test_store.py` — `"승인된 요청은 같은 종류·같은 장소 키로만 찾고, 대기·거절 요청은 찾지 않는다"`
   - 승인된 "서울숲" 후보 요청 → `find_approved(후보 추가, "서울숲")`이 찾음
   - 같은 장소의 출발 알림 종류로 찾기 → `None`
   - 대기·거절 요청만 있음 → `None`
   - 승인된 요청이 두 개 → 번호가 큰 것

### 4-3. Phase 3

#### 쓰기 도구

5. [x] `[NEW]` `tests/test_assistant_tools.py` — `"승인 도구는 승인된 요청이 있을 때만 후보를 추가하고 출발 알림을 등록한다"`
   - 승인된 후보 요청 있음 → 후보 상태 추가됨
   - 승인된 출발 알림 요청 있음 → 예약된 출발 알림 1개, 출발 시각은 요청의 만료 시각
   - 대기 요청만 있음 → `NOT_APPROVED`, 후보 상태와 출발 알림 그대로

6. [x] `[NEW]` `tests/test_assistant_tools.py` — `"기억, 바쁜 주말, 다녀온 곳을 저장한다"`
   - `save_memory("키즈카페는 싫어")` → 기억 목록에 그 문장
   - `mark_weekend_busy("2026-12-13")` → 바쁜 주말에 2026-12-12
   - `mark_visited("서울숲", "2026-12-12")`, 후보 없음 → 출처 "부모" 후보가 생기고 2027-01-10 23:59 질문 불가
   - 날짜 "12월 12일" → `DATE_FORMAT_ERROR`, 저장 없음

#### 기록 복원

7. [x] `[NEW]` `tests/test_assistant_tools.py` — `"혼잡도 기록은 대화 기록의 check_crowd 결과에서 다시 만들고, 형식 오류 문장은 건너뛴다"`
   - `check_crowd` 도구 결과 JSON 하나와 `TIME_FORMAT_ERROR` 하나 → `CrowdResult` 1개, 상태와 단계가 원래 값과 같음

### 4-4. Phase 4

#### 멈춤과 재개

8. [x] `[NEW]` `tests/test_runner.py` — `"비서가 세 곳을 후보로 묻으면 질문 세 개로 멈추고, 답한 곳만 바로 추가되며 나머지는 계속 기다린다"`
   - 가짜 모델이 `propose_candidate` 세 번을 한 턴에 부름 → 질문 3개, 후보 3곳 모두 제안됨
   - 첫 질문에 [추가] → 그 장소만 추가됨, 열린 질문 2개
   - 나머지 두 질문에 답 → 열린 질문 0개, 판단이 나옴

9. [x] `[NEW]` `tests/test_runner.py` — `"프로그램을 다시 만들어도 같은 체크포인트 파일로 멈춘 지점부터 이어진다"`
   - 첫 `Assistant`로 멈춤 → 체크포인트 파일과 DB만 남기고 새 `Assistant` 생성 → [추가]가 그 장소를 추가함

#### 질문 전 검사

10. [x] `[NEW]` `tests/test_runner.py` — `"묻지 말아야 할 질문은 보이지 않고, 비서에게 이유를 돌려준다"`
    - "다시 보지 않기" 장소 후보 질문 → 질문 0개, 도구 결과에 "다시 보지 않기로 한 장소"
    - 답을 기다리는 장소를 다시 물음 → 질문 0개, "이미 답을 기다리는 장소"
    - 바쁜 주말의 추천 → 질문 0개, 수정 내용이 도구 결과에 있음
    - 혼잡도 도구 결과 없이 혼잡도 근거를 단 추천 → 질문 1개, 문장 끝에 "{장소}은 혼잡도 정보가 없어요."
    - 질문으로 보인 추천 → 보낸 추천 기록 1개

#### 거절과 만료

11. [x] `[NEW]` `tests/test_runner.py` — `"거절하면 이번엔 패스는 다음 탐색까지, 다시 보지 않기는 영원히 빼고 기억에 문장을 남긴다"`
    - 2026-12-09 21:00 [이번엔 패스] → 2026-12-16 19:59 질문 불가, 20:00 질문 가능, 기억 "서울숲은 이번엔 패스"
    - [다시 보지 않기] → 2027년에도 질문 불가, 기억 "서울숲은 다시 보지 않기"
    - 거절 뒤 그 장소 후보 상태가 추가됨이 아님

12. [x] `[NEW]` `tests/test_runner.py` — `"만료된 질문에 답하면 실행하지 않는다"`
    - 후보 질문 만료 2026-12-16 20:00, 19:59 [추가] → 추가됨
    - 같은 조건, 20:00 [추가] → `ApprovalExpiredError`, 후보 그대로
    - 출발 시각 10:20 추천, 10:20 [등록] → `ApprovalExpiredError("이미 지난 시각입니다.")`, 출발 알림 없음

13. [x] `[NEW]` `tests/test_runner.py` — `"질문 종류에 맞지 않는 버튼은 받지 않는다"`
    - 후보 질문에 [등록] → `WrongAnswerError`, 승인 요청 대기 그대로

#### 미완료

14. [x] `[NEW]` `tests/test_runner.py` — `"추천을 승인했는데 출발 알림이 저장되지 않으면 그 단계는 미완료다"`
    - [등록] 뒤 출발 알림 저장됨 → 완료
    - `Store.save_reminder`가 아무것도 저장하지 않게 바꾸고 [등록] → 미완료, 이유 "추천을 승인했는데 출발 알림이 등록되지 않았습니다."

#### 출발 알림

15. [x] `[NEW]` `tests/test_runner.py` — `"출발 시각이 된 출발 알림을 돌려주고 보냄으로 바꾸며, 그 장소를 30일 동안 뺀다"`
    - 출발 10:20, 10:19 → 0개
    - 10:20 → 1개, 다시 부르면 0개
    - 그 장소 후보 → 2027-01-11 10:19 추천 불가, 10:20 추천 가능

#### 예약 실행

16. [x] `[NEW]` `tests/test_runner.py` — `"예약 실행은 프로필이 없거나 알림이 꺼져 있으면 비서를 부르지 않고 이유를 남긴다"`
    - 프로필 없음 → 모델 호출 0회, 멈춘 이유 "가족 프로필이 없습니다."
    - 알림 끔 → 모델 호출 0회, "알림이 꺼져 있습니다."
    - 둘 다 아님 → 첫 메시지에 `RECOMMEND_MESSAGE`, 실행 ID `20261212-0800-recommend`

### 4-5. Phase 5

#### 실행 기록

17. [x] `[NEW]` `tests/test_runlog.py` — `"실행 단계마다 입력, 도구 호출과 결과, 판단, 코드 검사, 질문, 최종 행동, 완료 여부, 토큰 수가 담긴 파일을 남긴다"`
    - 도구 호출 1개와 판단이 있는 단계 → 파일 `{runs_dir}/{실행 ID}-start.md`에 각 제목과 도구 이름, 판단 행동, "토큰 수: 30"(10과 20의 합)
    - 질문만 있는 단계 → 최종 행동 "승인 대기"
    - 미완료 단계 → "완료: 아니오 — {이유}"
    - 600자 도구 결과 → 500자와 "…"

### 4-6. Phase 6

#### 터미널 입력

18. [x] `[NEW]` `tests/test_cli.py` — `"profile과 schedule 명령은 프로필과 예약 시각 세 가지 선택을 저장한다"`
    - `profile --child 2021-05 --region 성남시 --car` → 아이 1명 2021년 5월, 차 있음
    - `schedule ok` → 기본 예약, 알림 켬
    - `schedule change --search "목 21:00" --recommend "일 07:30"` → 목요일 21:00, 일요일 07:30
    - `schedule off` → 알림 끔

19. [x] `[NEW]` `tests/test_cli.py` — `"message·answer·questions·tick 명령은 질문 번호와 결과를 출력한다"`
    - 질문으로 멈춘 `message` → 출력에 `[질문 1]`
    - `answer 1=추가` → 출력에 추가 결과, 종료 코드 0
    - `answer 1=등록`(후보 질문) → 오류 문장, 종료 코드 1
    - `tick --now` 출발 시각 → `[출발 알림] 서울숲`

20. [x] `[NEW]` `tests/test_cli.py` — `"모델은 실행 단계마다 다른 기록 폴더를 쓴다"`
    - `message` 뒤 `answer 1=추가` → `model_for`가 받은 단계 `start`, `answer-1`

### 수동 확인

시점: Phase 6 완료 뒤. 장소: 노트북 터미널. `.env`에 `GOOGLE_API_KEY`, `LANGSMITH_API_KEY`, `AIRANG_MODE=real`, `SEOUL_API_KEY=sample`을 넣는다.

#### 처음 시작

- [x] `profile`과 `schedule ok`를 낸다 → `questions`가 "없음"을 출력하고, DB에 프로필과 예약이 있다.

#### 토요일 아침

- [x] 후보 `광화문·덕수궁`을 추가된 상태로 두고 `run recommend --now "<가까운 토요일> 08:00"`을 낸다 → 추천이면 `[질문 N] 광화문·덕수궁` 줄이 나오고, 보류나 침묵이면 이유가 나온다.
- [x] 추천 질문에 `answer N=등록`을 낸다 → 출발 알림 등록 결과가 나오고 완료로 기록된다.
- [x] 프로그램을 끝낸 뒤 다른 질문에 `answer`를 낸다 → 멈춘 지점부터 이어진다.
- [x] `tick --now <출발 시각>`을 낸다 → `[출발 알림]` 줄이 나온다.

#### 부모 메시지

- [x] `message "서울숲 다녀왔어"`를 낸다 → `mark_visited`가 불리고 `runs/` 파일에 그 호출이 있다.
- [x] `message "이번 주말엔 할머니 댁 가"`를 낸다 → `mark_weekend_busy`가 불린다.

#### 기록

- [x] 각 실행의 `runs/*.md`에 입력, 도구 호출과 결과, 판단, 토큰 수가 있다.
- [x] LangSmith `airang` 프로젝트에 같은 실행이 보인다. 2026-12-16 확인: "서울숲 다녀왔어" 실행에서 `mark_visited`가 보였다.
- [x] `fixtures/llm/`과 `runs/`에 키 문자열이 없다.
- [x] `AIRANG_MODE=replay`와 새 DB·체크포인트 파일로 같은 명령을 같은 순서로 내면 같은 질문과 판단이 나온다. 녹화한 모델 응답을 지웠다(2026-12-15-departure-request-prompt Dec-8). 2026-12-18 확인: 재녹화 뒤 `OPENAI_API_KEY`를 비우고 `scenario` 재생 모드로 13개 장면이 모두 통과했다. 장면마다 새 DB와 체크포인트를 쓴다.

---

## 5. Prerequisites

- `uv add langgraph-checkpoint-sqlite`로 의존성을 더한다(Phase 4 시작 전).
- 테스트는 `load_settings()`를 부르지 않는다. 설정은 `Settings(...)`로 만들고 `LANGSMITH_TRACING=false`로 둔다.
- 수동 확인은 서울 샘플 키로 `광화문·덕수궁`만 혼잡도가 조회된다.
- `runs/` 폴더는 커밋한다. 제출용 기록만 남기는 정리는 T11에서 한다.

---

## 6. Glossary

| 용어 | 뜻 | 코드 |
|-----|----|-----|
| 멈춘 호출 | 승인을 기다리며 멈춘 승인 도구 호출 하나 | `PausedCall`, `Interrupt` |
| 질문 | 부모에게 보이는 승인 요청과 문장 | `Question` |
| 버튼 | 부모의 답 네 종류 | `Answer` |
| 실행 ID | 체크포인터와 기록 폴더가 쓰는 실행 하나의 이름 | `thread_id` |
| 단계 | 실행 ID 안의 시작 또는 답 하나로 이어 간 부분 | `start`, `answer-{번호}` |
| 다녀옴 | 부모가 다녀왔다고 말했거나 출발 알림을 보낸 일 | `Candidate.mark_visited()` |
| 미완료 | 판단이 요구한 행동을 하지 않고 끝난 단계 | `StepResult.completed` |

---

## 7. Backlog

- 7-1. 대화로 프로필 수정 도구 — 출처: Scope Out(T7, Dec-5)
- 7-2. 휴관 제외 도구, 출발 알림 직전 재확인과 정정 알림 — 출처: Scope Out(T8, Dec-5)
- 7-3. 대화로 예약 시각 변경, 알림 끄고 켜기 — 출처: Scope Out(T9, Dec-5)
- 7-4. 시나리오 파일로 `cli.py` 명령 순서 재생 — 출처: Scope Out(T10)
- 7-5. 쓰기 도구 병렬 호출 때 저장소 잠금 — 출처: Scope Out, T5 7-7
- 7-6. 만료된 질문의 멈춘 호출은 체크포인트에 계속 남는다. 쌓이면 정리 명령을 만든다 — 출처: 자체 검토
- 7-7. 대기 중에 다녀옴이 기록된 장소에 [이번엔 패스]를 누르면 `pass_until`이 30일 기한을 더 이른 다음 탐색 시각으로 덮어쓴다. `mark_visited`처럼 더 늦은 기한을 남기게 고친다 — 출처: T6 최종 리뷰
- 7-8. 출발 알림 질문을 코드 검사로 막을 때 `corrections[0].detail`을 이유로 돌려준다. 행동을 바꾼 규칙의 보정을 골라 돌려준다 — 출처: T6 사이클 리뷰
- 7-9. `tick` 출력이 장소 표시 이름 대신 공백을 뺀 `place_key`를 보인다 — 출처: T6 사이클 리뷰
