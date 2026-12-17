# T6b 대화형 터미널

> `uv run python -m airang.cli chat` 한 화면에서 부모 메시지를 이어서 보내고, 비서가 앞 대화를 기억하며 답한다. 비서가 도구를 부를 때마다 진행 상황이 한 줄씩 보이고, 승인 질문은 화살표로 고른다.

---

## 1. Context

### 배경

- T6의 `cli.py`는 명령 하나를 처리하고 끝난다. 메시지마다 새 실행 ID를 써서 앞 대화를 모른다.
- `chat`은 텔레그램(T7)을 붙이기 전에 대화 흐름을 확인하는 화면이다. spec 순서는 T6b → T12 → T7~T9다.
- `chat`을 연 동안 실행 ID 하나를 써서 앞 대화를 기억한다(Dec-1).
- 그 대화에 답 안 한 질문이 있으면 먼저 답해야 다음 메시지를 받는다(Dec-2).
- 화면은 입력창, 도구 진행 표시, 화살표 선택으로 만든다(Dec-5).

### 외부 제약

- 답을 기다리는 질문이 있는 실행 ID에 새 부모 메시지를 넣으면 Deep Agents가 그 멈춘 호출을 취소한다. 취소된 호출 자리에 "취소됨" 도구 결과가 들어간다. 그 뒤 옛 질문을 재개해도 도구는 실행되지 않는다. 직접 확인했다.
- `prompt_toolkit` 3.0.53의 `choice(message, options=[(값, 표시)])`는 화살표로 고른 값을 돌려준다. Ctrl-C를 누르면 `KeyboardInterrupt`가 난다. 직접 확인했다.
- LangChain 콜백은 `config["callbacks"]`로 넘긴다. 도구가 실행되기 직전에 `BaseCallbackHandler.on_tool_start(serialized, input_str, **kwargs)`가 불린다. `serialized["name"]`이 도구 이름이다.
- 승인 미들웨어로 멈춘 도구는 실행되지 않는다. 그래서 멈춘 도구는 진행 표시가 뜨지 않는다.
- 심사 기준에 "화면의 화려함에는 가점이 없다"고 적혀 있다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 한 대화 안에서는 앞서 주고받은 메시지를 비서가 기억한다 | "거기"처럼 앞 대화를 가리키는 말을 알아듣지 못한다 | `[사용자확인]` |
| 대화에 답을 기다리는 질문이 있으면 새 메시지를 비서에게 넘기지 않고 먼저 답하라고 알린다. 만료된 질문은 막지 않는다 | 질문이 부모 답 없이 취소되어, 외부 행동 전 승인 기록이 끊긴다 | `[사용자확인]` |
| 후보 추가와 출발 알림 등록은 부모가 승인한 뒤에만 실행된다 | 대회의 외부 행동 전 승인 요건을 어긴다 | `[문서]` |
| 대화의 메시지마다 `runs/`에 기록 파일이 하나씩 남고, 앞 메시지의 기록을 덮어쓰지 않는다 | 실행 기록을 따라갈 수 없다 | `[문서]` |

### 기존 패턴

- 업무 규칙은 `Assistant`(`airang/assistant/runner.py`)에 있다. 입력기는 읽고 출력만 한다(T6 Dec-13).
- `Assistant.answer(approval_id, answer, now)`는 `PausedCall.thread_id`로 멈춘 대화를 찾아 재개한다. `chat`도 그대로 쓴다.
- `Assistant.open_questions(now)`, `due_reminders(now)`, `scheduled(kind, now)`, `new_thread_id(now, kind)`를 그대로 쓴다.
- 결과 출력은 `cli._print_step()`과 `_print_question()`의 문장 형식을 따른다.
- 테스트는 `tests/test_runner.py`의 `_asking_model()`, `_answer_model()`처럼 정해진 `AIMessage`를 돌려주는 가짜 모델을 쓴다. `Settings`는 `runs_dir=tmp_path / "runs"`로 만든다.
- `cli.build_app(settings)`가 실제 `Assistant`를 만든다.

### 기존 코드의 함정

#### 함정 1. `start()`는 단계 이름과 앞 메시지 수를 고정한다

**현재 코드**
- `airang/assistant/runner.py` `Assistant.start()` — `self._agent(thread_id, "start", now)`
- `airang/assistant/runner.py` `Assistant.start()` — `self._settle(..., before=0, ...)`

**왜 문제인가**: 같은 실행 ID에 두 번째 메시지를 넣으면 `runs/{실행 ID}-start.md`와 모델 응답 기록 폴더 `start`를 덮어쓰고, 결과에 앞 대화의 메시지가 모두 섞인다.

| 조건 | 현재 | 기대 |
|---|---|---|
| 같은 실행 ID에 두 번째 메시지 | 단계 `start`, 메시지 처음부터 | 단계 `turn-2`, 두 번째 메시지 이후만 |

**→ 신규는**
1. 대화 메시지는 새 메서드 `Assistant.say()`로 보낸다(Dec-7).
2. 단계 이름은 저장된 대화의 부모 메시지 수에 1을 더한 `turn-{n}`이다.
3. `before`는 저장된 대화의 메시지 수다.

**기존 코드**: `start()`는 그대로 둔다. `message`·`run` 명령과 T6 테스트가 쓴다(Dec-7).

#### 함정 2. `main()`이 `KeyError`를 통째로 잡는다

**현재 코드**
- `airang/cli.py` `main()` — `except (DomainError, KeyError)`

**왜 문제인가**: 잘못 입력한 버튼 단어를 잡으려던 것이지만, 비서 안쪽의 버그로 나는 `KeyError`도 한 줄 문장으로 숨긴다.

**→ 신규는**
1. `chat`은 버튼을 화살표 선택으로 받아 단어를 잘못 칠 일이 없다.
2. `ChatSession`은 `DomainError`만 잡아 문장을 보여 준다. 없는 질문 번호는 `ChatSession`이 먼저 확인한다.

**기존 코드**: `main()`은 이번에 고치지 않는다. `chat` 범위 밖이다.

## 2. Scope

### In
- `Assistant.say()`: 같은 대화에 이어서 메시지를 보낸다. 답 안 한 질문이 있으면 막는다.
- `Assistant` 생성자의 `callbacks`: 도구 진행 표시를 받는다.
- `airang/chat.py`: `ChatSession`, `ToolProgress`, `run_chat()`.
- `cli.py`의 `chat` 하위 명령.
- 의존성 `prompt-toolkit`.

### Out
- 마지막 대화를 이어서 여는 기능 → 7-1. 이번에는 매번 새 대화로 시작한다(Dec-6).
- 비서 답을 글자 단위로 흘려 보여 주기 → 7-2. 판단을 정해진 형식으로 받는 구조라 답이 다 만들어진 뒤에 보인다.
- `chat` 안의 `profile`·`schedule` 입력 → 7-3. 처음 한 번만 쓰므로 기존 명령으로 한다.
- 입력할 때마다 출발 알림 자동 확인 → 7-4. `/tick`으로만 본다(Dec-4).

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|------|----------|------|
| 1 | 같은 대화에 이어 말하기 | 4-1~4-3 통과 | done |
| 2 | 대화 세션 | 4-4~4-8 통과 | done |
| 3 | 화면 연결 | 4-9 통과 | done |

정비 해당 없음 — `Assistant`에 메서드 `say()`와 생성자 인자 하나를 더하고, 새 파일 `chat.py`를 만드는 것으로 들어간다. 기존 분기는 바꾸지 않는다.

### Phase 1. 같은 대화에 이어 말하기

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `airang/domain.py` | `QuestionsPendingError(DomainError)` |
| `airang/assistant/runner.py` | `Assistant.__init__(..., callbacks=())`, `Assistant.say()`, `Assistant._history()`, `_config(thread_id, callbacks=())` |

#### 비즈니스 로직

`Assistant.say(message, now, thread_id)`
1. 저장소의 열린 질문 가운데 `PausedCall.thread_id`가 이 대화인 것을 찾는다. 하나라도 있으면 `QuestionsPendingError("먼저 [질문 {번호들}]에 답해 주세요.")`를 낸다. 만료된 질문은 열린 질문이 아니므로 막지 않는다.
2. 체크포인터에서 이 대화의 저장된 메시지를 읽는다. 없으면 빈 목록이다.
3. 단계 이름은 `turn-{저장된 HumanMessage 수 + 1}`이다.
4. 새 부모 메시지로 비서를 실행하고, `_settle(..., before=저장된 메시지 수)`로 질문·판단을 정리한다.
5. `_recorded()`로 `runs/{실행 ID}-turn-{n}.md`를 남긴다.

`callbacks`는 `start`, `say`, `answer`의 실행 설정에 모두 들어간다. 콜백이 없으면 지금과 같다.

#### 코드 스니핏

```python
# airang/domain.py
class QuestionsPendingError(DomainError):
    pass
```

```python
# airang/assistant/runner.py
class Assistant:
    def __init__(self, deps: AssistantDeps, checkpointer, model_for: Callable[[str, str], BaseChatModel],
                 callbacks: Sequence[BaseCallbackHandler] = ()):
        self._deps = deps
        self._checkpointer = checkpointer
        self._model_for = model_for
        self._callbacks = tuple(callbacks)
        graph = StateGraph(AgentState)  # (Dec-11) 모델 없이 저장된 메시지를 읽는 그래프
        graph.add_node("noop", lambda state: {})
        graph.set_entry_point("noop")
        self._reader = graph.compile(checkpointer=checkpointer)

    def say(self, message: str, now: datetime, thread_id: str) -> StepResult:
        now = require_kst(now)
        waiting = [approval.id for approval, call in self._deps.store.list_open_questions(now)
                   if call.thread_id == thread_id]
        if waiting:
            numbers = ", ".join(str(it) for it in waiting)
            raise QuestionsPendingError(f"먼저 [질문 {numbers}]에 답해 주세요.")
        history = self._history(thread_id)
        step = f"turn-{sum(isinstance(it, HumanMessage) for it in history) + 1}"
        agent = self._agent(thread_id, step, now)
        config = _config(thread_id, self._callbacks)
        state = agent.invoke({"messages": [{"role": "user", "content": user_text(message, now)}]}, config)
        result = self._settle(agent, config, state, now, before=len(history), thread_id=thread_id, step=step)
        return self._recorded(result, now, message)

    def _history(self, thread_id: str) -> list:  # (Dec-11)
        return self._reader.get_state(_config(thread_id)).values.get("messages", [])


def _config(thread_id: str, callbacks: Sequence[BaseCallbackHandler] = ()) -> dict:
    return {"configurable": {"thread_id": thread_id}, "callbacks": list(callbacks)}
```

`start()`와 `answer()`의 `_config(thread_id)`는 `_config(thread_id, self._callbacks)`로 바꾼다. `new_thread_id()`와 `_history()`는 콜백 없이 부른다.

### Phase 2. 대화 세션

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `airang/chat.py` | `ChatSession`, `ToolProgress`, `TOOL_LABELS`, `HELP` |

#### 비즈니스 로직

`ChatSession(app, thread_id, now, show, ask)`는 입력 한 줄을 `handle(line)`으로 처리한다. `handle`은 `chat`을 계속하면 `True`, 끝내면 `False`를 돌려준다.

| 입력 | 처리 |
|---|---|
| 빈 줄 | 아무것도 하지 않는다 |
| `/quit` | `False`를 돌려준다 |
| `/help` | `HELP`를 보여 준다 |
| `/now 2026-12-19 08:00` | 세션 시각을 그 시각으로 바꾸고 "지금: 2026-12-19 08:00 (토)"를 보여 준다 |
| `/questions` | 열린 질문을 차례로 `ask`한다. [나중에]를 고를 수 있다. 없으면 "답을 기다리는 질문이 없습니다."를 보여 준다 |
| `/run search`, `/run recommend` | `app.scheduled(kind, now)` 결과를 보여 주고, 나온 질문을 [나중에]를 더해 `ask`한다 |
| `/tick` | `app.due_reminders(now)`를 `[출발 알림] ...` 줄로 보여 준다. 없으면 "보낼 출발 알림이 없습니다."를 보여 준다 |
| `/`로 시작하는 다른 입력 | "모르는 명령입니다. /help를 입력해 보세요."를 보여 준다 |
| 그 밖의 문장 | `app.say(line, now, thread_id)` 결과를 보여 주고, 나온 질문을 [나중에] 없이 `ask`한다 |

- 결과 보여 주기: 판단 메시지, 멈춘 이유, 미완료 이유, 실행 기록 경로 순서다. `cli._print_step()`과 같은 문장이다.
- 질문 묻기: `ask(question, later)`는 `Answer` 또는 `None`(나중에)을 돌려준다. 후보 질문은 [추가][이번엔 패스][다시 보지 않기], 출발 알림 질문은 [등록][이번엔 패스][다시 보지 않기]이고, `later`가 참이면 [나중에]를 더한다.
- 답을 받으면 `app.answer()` 결과를 보여 주고, 그 결과에서 새로 나온 질문도 같은 방식으로 묻는다.
- `DomainError`가 나면 그 문장을 보여 주고 계속한다. 대화 질문이 남아 `QuestionsPendingError`가 나면 문장을 보여 준 뒤 남은 질문을 바로 다시 묻는다.
- `ToolProgress(show)`는 `on_tool_start`에서 `TOOL_LABELS`의 이름으로 "· 블로그 검색 중…"을 보여 준다. 표에 없는 도구는 도구 이름을 그대로 쓴다.

#### 코드 스니핏

```python
# airang/chat.py
TOOL_LABELS = {
    "get_family_profile": "가족 프로필 확인", "list_memories": "기억 확인", "list_candidates": "후보 확인",
    "check_crowd": "혼잡도 확인", "check_weather": "날씨 확인", "search_blog_posts": "블로그 검색",
    "propose_candidate": "후보 추가", "schedule_departure": "출발 알림 등록", "save_memory": "기억 저장",
    "mark_weekend_busy": "바쁜 주말 저장", "mark_visited": "다녀온 곳 저장",
}
CHOICES = {ApprovalKind.CANDIDATE: (Answer.ADD, Answer.PASS, Answer.NEVER),
           ApprovalKind.DEPARTURE: (Answer.REGISTER, Answer.PASS, Answer.NEVER)}


class ToolProgress(BaseCallbackHandler):
    def __init__(self, show: Callable[[str], None]):
        self._show = show

    def on_tool_start(self, serialized: dict, input_str: str, **kwargs) -> None:
        name = serialized.get("name", "")
        self._show(f"· {TOOL_LABELS.get(name, name)} 중…")


class ChatSession:
    def __init__(self, app: Assistant, thread_id: str, now: datetime,
                 show: Callable[[str], None], ask: Callable[[Question, bool], Answer | None]):
        self._app = app
        self._thread_id = thread_id
        self.now = require_kst(now)
        self._show = show
        self._ask = ask

    def handle(self, line: str) -> bool:
        line = line.strip()
        if line == "/quit":
            return False
        try:
            if line.startswith("/"):
                self._command(line)
            elif line:
                self._step(self._app.say(line, self.now, self._thread_id), later=False)
        except QuestionsPendingError as error:
            self._show(str(error))
            self._ask_conversation_questions()
        except DomainError as error:
            self._show(str(error))
        return True

    def _step(self, result: StepResult, later: bool) -> None:
        for it in _step_lines(result):
            self._show(it)
        for it in result.questions:
            self._answer(it, later)

    def _answer(self, question: Question, later: bool) -> None:
        answer = self._ask(question, later)
        if answer is not None:
            self._step(self._app.answer(question.approval_id, answer, self.now), later)
```

`_command(line)`은 위 표의 `/help`, `/now`, `/questions`, `/run`, `/tick`을 나눠 처리한다. `/questions`와 `/run`은 `later=True`로 묻는다. `_ask_conversation_questions()`는 `app.open_questions(now)` 가운데 이 대화의 질문을 `later=False`로 다시 묻는다. 이 대화의 질문인지는 `Question`에 실행 ID가 없으므로 `Assistant.open_questions(now, thread_id)` 인자로 거른다.

```python
# airang/assistant/runner.py
    def open_questions(self, now: datetime, thread_id: str | None = None) -> list[Question]:
        return [Question(approval.id, approval.kind, call.place_name, call.message)
                for approval, call in self._deps.store.list_open_questions(now)
                if thread_id is None or call.thread_id == thread_id]
```

### Phase 3. 화면 연결

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `pyproject.toml` | 의존성 `prompt-toolkit>=3.0.53` |
| `airang/chat.py` | `run_chat(settings, now)`, `_choose(question, later)` |
| `airang/cli.py` | `chat` 하위 명령, `--now` 인자, `COMMANDS["chat"]` |

#### 비즈니스 로직

1. `run_chat()`은 `build_app(settings, callbacks=[ToolProgress(print)])`로 비서를 만든다.
2. 실행 ID는 `app.new_thread_id(now, "chat")`이다(Dec-6).
3. 시작할 때 "아이랑과 대화를 시작합니다. /help로 명령을 볼 수 있습니다."를 보여 준다.
4. `PromptSession().prompt("> ")`로 한 줄씩 받아 `session.handle()`에 넘긴다. `False`가 오거나 Ctrl-D(`EOFError`)면 끝낸다. Ctrl-C(`KeyboardInterrupt`)는 그 입력만 버린다.
5. 질문 선택은 `prompt_toolkit.shortcuts.choice()`다. 메시지는 `[질문 N] 장소 — 문장`이다. 선택 중 Ctrl-C를 누르면 [나중에]가 있는 질문은 나중에로 보고, 대화 질문은 다시 묻는다.
6. `build_app(settings, callbacks=())`에 콜백 인자를 더한다.

#### 코드 스니핏

```python
# airang/chat.py
def run_chat(settings: Settings, now: datetime | None) -> int:
    from airang.cli import build_app

    app = build_app(settings, callbacks=[ToolProgress(print)])
    start = now or datetime.now(KST)
    session = ChatSession(app, app.new_thread_id(start, "chat"), start, print, _choose)
    print("아이랑과 대화를 시작합니다. /help로 명령을 볼 수 있습니다.")
    prompt = PromptSession()
    while True:
        try:
            line = prompt.prompt("> ")
        except KeyboardInterrupt:
            continue
        except EOFError:
            return 0
        if not session.handle(line):
            return 0


def _choose(question: Question, later: bool) -> Answer | None:
    options = [(it, f"[{it}]") for it in CHOICES[question.kind]]
    if later:
        options.append((None, "[나중에]"))
    while True:
        try:
            return choice(f"[질문 {question.approval_id}] {question.place_name} — {question.message}",
                          options=options)
        except KeyboardInterrupt:
            if later:
                return None
```

```python
# airang/cli.py
def _chat(app: Assistant | None, args, now: datetime) -> int:
    return run_chat(load_settings(), now if args.now else None)
```

`main()`은 `args.command == "chat"`이면 `build_app()`을 부르지 않고 `_chat()`으로 넘긴다. `run_chat()`이 콜백을 넣어 직접 만든다.

## 4. Verification

### 4-1. Phase 1

#### 이어 말하기

1. [x] `[NEW]` `tests/test_runner.py` — `"같은 대화에 이어 보낸 메시지는 앞 대화를 모델에 함께 넘기고 단계 이름을 turn-1, turn-2로 나눈다"`
   - 두 번째 `say()`에서 모델이 받은 메시지에 첫 번째 부모 메시지가 들어 있다
   - `model_for`가 받은 단계가 `turn-1`, `turn-2`다
   - 두 번째 결과의 `messages`에 첫 번째 부모 메시지가 없다
   - `runs/`에 `{실행 ID}-turn-1.md`와 `{실행 ID}-turn-2.md`가 따로 있다

#### 답 먼저

2. [x] `[NEW]` `tests/test_runner.py` — `"대화에 답을 기다리는 질문이 있으면 새 메시지를 비서에게 넘기지 않고, 만료됐거나 다른 대화의 질문은 막지 않는다"`
   - 후보 질문 만료 2026-12-16 20:00. 같은 대화에 19:59 `say()` → `QuestionsPendingError("먼저 [질문 1]에 답해 주세요.")`, 모델 호출 없음
   - 같은 대화에 20:00 `say()` → 실행된다
   - 다른 대화의 질문이 열려 있을 때 이 대화에 `say()` → 실행된다
   - 질문에 [추가]로 답한 뒤 같은 대화에 `say()` → 실행된다

#### 진행 표시

3. [x] `[NEW]` `tests/test_runner.py` — `"비서가 도구를 실행할 때마다 넘겨받은 콜백에 도구 이름을 알린다"`
   - `list_candidates`를 부르는 가짜 모델 → 콜백이 `list_candidates`를 받는다
   - 승인으로 멈춘 `propose_candidate`는 받지 않는다

- [x] `[REGRESSION]` `tests/test_runner.py` 전체 — `start()`, `answer()`, `scheduled()`가 그대로 통과한다

### 4-2. Phase 2

#### 대화

4. [x] `[NEW]` `tests/test_chat.py` — `"문장 입력은 같은 대화로 비서에게 넘기고 판단 메시지를 보여 준다"`
   - 두 번 입력 → 두 번 모두 같은 실행 ID로 `say()`가 불린다
   - 빈 줄 → 아무것도 하지 않는다

#### 질문 선택

5. [x] `[NEW]` `tests/test_chat.py` — `"대화에서 나온 질문은 나중에 없이 묻고, 고른 버튼으로 바로 실행한다"`
   - 후보 질문 → `ask(question, later=False)`, [추가]를 고르면 후보가 추가됨 상태다
   - 질문이 남은 채 문장을 입력하면 "먼저 [질문 1]에 답해 주세요."를 보여 주고 그 질문을 다시 묻는다

6. [x] `[NEW]` `tests/test_chat.py` — `"/run과 /questions의 질문은 나중에를 고를 수 있고, 나중에를 고르면 질문이 열린 채 남는다"`
   - `/run search` → `ask(question, later=True)`. 나중에(`None`)를 고르면 `open_questions()`에 그 질문이 남는다
   - `/questions` → 같은 질문을 다시 묻고, [이번엔 패스]를 고르면 열린 질문이 없다
   - 열린 질문이 없을 때 `/questions` → "답을 기다리는 질문이 없습니다."

#### 시각과 알림

7. [x] `[NEW]` `tests/test_chat.py` — `"/now로 옮긴 시각으로 질문 만료와 출발 알림을 판단한다"`
   - 출발 10:20 알림. `/now 2026-12-19 10:19` 뒤 `/tick` → "보낼 출발 알림이 없습니다."
   - `/now 2026-12-19 10:20` 뒤 `/tick` → `[출발 알림]` 줄
   - `/now 2026-12-19 08:00` → "지금: 2026-12-19 08:00 (토)"
   - `/now 내일` → 시각 형식 오류 문장, 세션 시각은 그대로

#### 명령

8. [x] `[NEW]` `tests/test_chat.py` — `"/quit은 대화를 끝내고, 모르는 명령은 도움말을 안내한다"`
   - `/quit` → `handle()`이 `False`
   - `/hello` → "모르는 명령입니다. /help를 입력해 보세요."
   - `/help` → 명령 목록

### 4-3. Phase 3

#### 화면 연결

9. [x] `[NEW]` `tests/test_cli.py` — `"chat 명령은 설정으로 대화 화면을 열고 다른 명령은 그대로 동작한다"`
   - `main(["chat", "--now", "2026-12-19 08:00"])` → `run_chat`이 `2026-12-19 08:00`을 받는다. `run_chat`은 테스트에서 가짜로 바꾼다
   - `main(["questions"], app)` → 기존 출력 그대로

- [x] `[REGRESSION]` `tests/test_cli.py` 전체

### 수동 확인

`AIRANG_MODE=real`, 시험용 `AIRANG_DB_PATH`·`AIRANG_CHECKPOINT_PATH`로 프로젝트 폴더에서 확인한다. 먼저 `profile`과 `schedule ok`를 낸다.

#### 대화
- [x] `chat`을 열고 "이번 주말에 서울숲 어때?"를 보낸 뒤 "거기 사람 많아?"를 보낸다 → 두 번째 답이 서울숲 혼잡도를 말한다. 2026-12-17 확인: "이번 토요일 오전 서울숲공원 혼잡도는 예측 범위 밖이라 확인할 수 없어요."
- [x] 메시지를 보낸 동안 "· 혼잡도 확인 중…"처럼 도구 진행 줄이 나온다. 2026-12-17 확인: `· 혼잡도 확인 중…`, `· 후보 확인 중…`이 보였다.
- [x] 위·아래 키로 앞서 입력한 문장을 다시 부를 수 있다. 2026-12-17 확인.

#### 질문
- [x] "여기 가 보고 싶어: 국립중앙박물관"을 보낸다 → 화살표 선택이 뜨고, [추가]를 고르면 추가 결과가 나온다. 2026-12-17 확인: "국립중앙박물관을 나들이 후보에 추가했어요."
- [x] 선택이 뜬 상태에서 Ctrl-C를 누른다 → 같은 질문이 다시 뜬다. 2026-12-17 확인.
- [x] `/run recommend`를 낸다 → 추천 질문에 [나중에]가 있고, 고르면 대화로 돌아온다. `/questions`로 그 질문이 다시 뜬다. 2026-12-17 확인.

#### 시각
- [x] `/now <가까운 토요일> 08:00` 뒤 `/run recommend`, [등록], `/now <출발 시각>`, `/tick` → `[출발 알림]` 줄이 나온다. 2026-12-17 확인: 목요일에 등록하고 `/now 2026-12-19 10:00`, `/tick`으로 `[출발 알림]`이 나왔다.

#### 기록
- [x] `runs/`에 `{실행 ID}-turn-1.md`, `{실행 ID}-turn-2.md`가 따로 있다. 2026-12-17 확인.
- [x] `chat`을 끝내고 다시 열면 새 실행 ID로 시작한다. 2026-12-17 확인: `20261217-2306-chat` 다음에 `20261217-2320-chat`으로 시작했다.

## 5. Prerequisites

- `uv add prompt-toolkit`.
- 실제 모드 수동 확인에는 `.env`의 Gemini, 네이버, 서울 열린데이터 키가 필요하다.
- 화살표 선택과 입력창은 실제 터미널에서만 동작한다. 자동 테스트는 `ChatSession`에 가짜 `show`·`ask`를 넣어 확인한다.

### 배포 전 작업

없음

## 6. Glossary

| 용어 | 뜻 | 코드 |
|---|---|---|
| 대화 | `chat`을 연 동안 이어지는 메시지들. 실행 ID 하나를 쓴다 | `ChatSession`, `thread_id` |
| 대화 질문 | 지금 대화에서 나온 승인 질문. [나중에]가 없다 | `ask(question, later=False)` |
| 세션 시각 | `chat`이 판단에 쓰는 지금 시각. `/now`로 옮긴다 | `ChatSession.now` |
| 진행 표시 | 비서가 도구를 실행할 때 보이는 한 줄 | `ToolProgress` |

## 7. Backlog

- 7-1. `chat`을 다시 열 때 마지막 대화를 이어서 여는 기능 — 출처: Scope Out(Dec-6)
- 7-2. 비서 답을 글자 단위로 흘려 보여 주기 — 출처: Scope Out
- 7-3. `chat` 안에서 프로필·예약 입력 — 출처: Scope Out
- 7-4. 입력할 때마다 출발 알림 자동 확인 — 출처: Scope Out(Dec-4)
- 7-5. `cli.main()`이 `KeyError`를 통째로 잡는 문제 — 출처: 기존 코드의 함정 2
- 7-6. 대화가 길어질 때 앞 메시지 요약 — 출처: Dec-1 비용
- 7-7. `/run`, `/questions`, 남은 질문 다시 묻기에서 나는 `DomainError`도 문장으로 보여 주기(지금은 문장 입력에서만 잡는다) — 출처: TDD 최종 리뷰 Minor
- 7-8. `build_app(settings, callbacks)`, `run_chat`, `_choose` 자동 테스트 없음 — 수동 확인으로 대신 — 출처: TDD 최종 리뷰 Minor
