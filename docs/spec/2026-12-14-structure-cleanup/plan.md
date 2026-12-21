# 구조 정리와 잘못된 동작 4개 고치기

> 동작을 바꾸지 않고 큰 파일을 책임별로 나눈다. 텔레그램(T7~T9)이 대화 흐름과 목록 규칙을 같이 쓸 수 있게 한다. 정리 뒤에 코드 탐색에서 찾은 잘못된 동작 4개를 따로 고친다.

---

## 1. Context

### 배경

- `airang/chat.py`(388줄)에 대화 흐름 `ChatSession`과 prompt_toolkit 화면 함수가 함께 있다.
- 목록 규칙("같은 종류가 둘 이상이면 목록, 고르지 않은 곳은 [이번엔 패스]")이 `ChatSession._answer_all()` 안에 화면 콜백과 섞여 있다.
- `ChatSession`은 `ask`·`pick`이 부모 답을 받을 때까지 멈춰 기다린다. 텔레그램 버튼은 답이 나중에 따로 와서 이 방식을 쓸 수 없다.
- `airang/assistant/runner.py`(364줄)에 대화 진행, 승인 질문 검사 4개, 출발 알림 질문 문장 만들기가 섞여 있다.
- `airang/assistant/tools.py`(267줄)의 `build_tools()` 하나에 도구 16개가 있다.
- `run_chat()`이 함수 안에서 `airang.cli.build_app`을 가져오고 `cli.py`는 `airang.chat`을 가져온다.
- `domain.py`가 `config.py`의 기본 일정 상수 4개를 가져온다.
- 개발 도구가 `pytest`뿐이다.

### 외부 제약

- 마감은 12/21 20:00이다. 텔레그램 T7~T9와 제출물 T11이 남았다.
- 도구 순서, 도구 설명 문장, 시스템 프롬프트는 모델 입력이다. 하나라도 바뀌면 저장한 재생 응답 13개가 맞지 않는다.

### 도메인 불변성

이 작업은 도메인 규칙을 새로 만들지 않는다. 고치는 4개가 지키는 규칙은 아래와 같다.

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 출발 알림은 승인 하나에 한 번만 등록된다. | 같은 시각에 출발 알림이 두 번 온다. | `[코드추론]` (`schedule_alert`의 같은 검사) |
| 도구 인자 형식이 틀린 질문은 부모에게 묻지 않고 비서에게 이유를 알린다. 그 턴의 다른 질문과 판단은 계속된다. | 비서 한 턴이 통째로 실패해 부모가 답을 받지 못한다. | `[코드추론]` (`_alert_approval`의 형식 오류 처리) |
| 도메인 규칙에 걸린 답은 그 이유를 부모에게 문장으로 알린다. | 부모가 "처리하지 못했습니다"만 보고 무엇이 문제인지 모른다. | `[코드추론]` (`ChatSession._say()`의 `DomainError` 처리) |

### 기존 패턴

- 화면은 `show`·`ask`·`pick` 함수를 주입받아 테스트한다 — `tests/test_chat.py`의 `_session()`
- 승인 질문 검사는 막을 이유 문자열이나 `Question`을 돌려준다 — `Assistant._check_question()`
- 도메인 오류는 `DomainError`를 잇고 chat·cli가 문장으로 보인다 — `airang/domain.py`, `airang/cli.py:33`

### 기존 코드의 함정

#### 함정 1. 도구 순서와 설명 문장이 모델 입력이다

`현재 코드`
- `airang/assistant/tools.py` `build_tools()`의 반환 목록

`왜 문제인가` — 도구 순서나 설명 문장이 바뀌면 재생 응답의 입력 요약값이 달라진다. 그러면 재생 장면 13개가 모두 실패한다.

→ 신규는
1. `build_tools()`가 `TOOL_ORDER` 이름 순서표대로 도구를 합친다.
2. 도구 설명 문장과 인자 이름, 기본값은 한 글자도 바꾸지 않는다.

`기존 코드` — 고칠 것 없음. 순서를 지키는 규칙만 더한다 (Dec-10).

#### 함정 2. `tests/test_cli.py`가 `cli.build_app`과 `cli.run_chat`을 바꿔 끼운다

`현재 코드`
- `tests/test_cli.py:26`, `:228-229`, `:355-357`

`왜 문제인가` — 함수를 다른 모듈로 옮기고 `cli.py`가 다른 이름으로 부르면 테스트가 바꿔 끼운 함수가 쓰이지 않는다.

→ 신규는
1. `cli.py`는 `from airang.app import build_app`, `from airang.chat_screen import run_chat`처럼 같은 이름으로 가져와 모듈 이름으로 부른다.

`기존 코드` — 고칠 것 없음 (Dec-8).

#### 함정 3. 테스트 파일끼리 도우미를 가져다 쓴다

`현재 코드`
- `tests/test_chat.py`, `tests/test_scenario.py`, `tests/test_runlog.py`가 `tests.test_runner`를 가져온다.
- `tests/test_runner.py`가 `tests.test_assistant_tools`를 가져온다.

`왜 문제인가` — 테스트 파일 이름을 바꾸면 이 연결이 끊긴다.

→ 신규는
1. 테스트 파일은 옮기거나 이름을 바꾸지 않는다. 옮긴 이름의 import 줄만 고친다.

`기존 코드` — 고칠 것 없음.

---

## 2. Scope

- **In**: 기본 일정 상수·`parse_arrival` 이동, `airang/app.py`, 목록 규칙 모듈, chat 화면 분리, 승인 질문 검사 분리, 도구 모듈 분리, ruff, 잘못된 동작 4개 고치기
- **Out**: 계층 패키지로 옮기기 → 7-1
- **Out**: `ruff format`으로 전체 모양 맞추기 → 7-2

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 상수·시각 함수 이동과 `airang/app.py` | 동작 변경 없음, 4-0 통과 | done |
| 2 | 목록 규칙 모듈과 chat 화면 분리 | 동작 변경 없음, 4-0 통과 | done |
| 3 | 승인 질문 검사 분리 | 동작 변경 없음, 4-0 통과 | done |
| 4 | 도구 모듈 분리 | 동작 변경 없음, 4-0 통과 | done |
| 5 | ruff | 동작 변경 없음, 4-0·4-5 통과 | done |
| 6 | 잘못된 동작 4개 고치기 | 4-6 통과, 4-0 통과 | done |

Phase 1~5는 Tidy First 정비다. Phase마다 `refactor` 커밋 하나다. Phase 6은 고친 것마다 `fix` 커밋 하나다.

### Phase 1. 상수·시각 함수 이동과 `airang/app.py` (Dec-6, Dec-7, Dec-8)

| 파일 | 역할 |
|------|------|
| `airang/domain.py` | `DEFAULT_SEARCH_WEEKDAY` 등 상수 4개, `parse_arrival()`, `TIME_FORMAT_ERROR`를 받는다. `airang.config` import를 지운다. |
| `airang/config.py` | 상수 4개를 지운다. |
| `airang/app.py` | 신규. `build_app()`을 `cli.py`에서 옮긴다. |
| `airang/cli.py`, `airang/chat.py`, `airang/scenario.py`, `airang/assistant/*.py`, `tests/*.py` | 옮긴 이름의 import 줄만 고친다. |

```python
# airang/app.py
def build_app(settings: Settings, callbacks=(), recorder: Recorder | None = None) -> Assistant:
    ...  # cli.py의 본문을 그대로 옮긴다

# airang/cli.py
from airang.app import build_app  # cli.build_app 이름을 유지한다
```

### Phase 2. 목록 규칙 모듈과 chat 화면 분리 (Dec-1, Dec-11)

| 파일 | 역할 |
|------|------|
| `airang/assistant/questions.py` | 신규. `Question`을 `runner.py`에서 옮긴다. `QuestionList`, `group_questions()`를 둔다. |
| `airang/chat.py` | `ChatSession`, `HELP`, 명령 처리만 남긴다. `_answer_all()`이 `group_questions()`와 `QuestionList.answers()`를 쓴다. |
| `airang/chat_screen.py` | 신규. `question_card()`, `welcome_lines()`, `ask_profile()`, `alert_line()`, `ToolProgress`, `run_chat()`, `_choose()`, `_pick()`, `_check_list()`와 화면 상수를 옮긴다. |

**비즈니스 로직**

1. `group_questions(questions)`는 후보 추가가 둘 이상이면 여러 곳 고르기 `QuestionList`, 출발 알림이 둘 이상이면 한 곳 고르기 `QuestionList`를 만든다.
2. 나머지 질문은 카드로 묻는 목록으로 돌려준다. 질문 순서는 들어온 순서를 지킨다.
3. `QuestionList.answers(chosen)`는 고른 질문에 `yes` 답, 나머지에 `Answer.PASS`를 짝지어 돌려준다.

```python
@dataclass(frozen=True)
class QuestionList:
    kind: ApprovalKind
    many: bool
    yes: Answer
    questions: tuple[Question, ...]

    def answers(self, chosen: list[Question]) -> list[tuple[Question, Answer]]:
        return [(it, self.yes if it in chosen else Answer.PASS) for it in self.questions]


LIST_KINDS = ((ApprovalKind.CANDIDATE_ADD, True, Answer.ADD), (ApprovalKind.DEPARTURE, False, Answer.REGISTER))


def group_questions(questions: list[Question]) -> tuple[list[QuestionList], list[Question]]:
    lists = []
    rest = list(questions)
    for kind, many, yes in LIST_KINDS:
        same = tuple(it for it in questions if it.kind == kind)
        if len(same) < 2:
            continue
        lists.append(QuestionList(kind, many, yes, same))
        rest = [it for it in rest if it.kind != kind]
    return lists, rest
```

```python
# ChatSession
def _answer_all(self, questions: list[Question], later: bool) -> None:
    lists, rest = group_questions(questions)
    for group in lists:
        chosen = self._pick(list(group.questions), group.many, later)
        if chosen is None:
            continue
        for question, answer in group.answers(chosen):
            self._step(self._app.answer(question.approval_id, answer, self.now), later)
    for it in rest:
        self._answer(it, later)
```

### Phase 3. 승인 질문 검사 분리 (Dec-9)

| 파일 | 역할 |
|------|------|
| `airang/assistant/approvals.py` | 신규. `ApprovalChecker`가 `check()`, `source()`, `_alert()`, `_departure()`, `_candidate()`를 갖는다. `departure_lines()`, `_arrival_weather()`, `_place_crowd()`, `_proposer()`, `SEARCH_NO_CANDIDATE`를 옮긴다. |
| `airang/assistant/runner.py` | `Assistant`가 `ApprovalChecker`를 만들어 `_settle()`과 `open_questions()`에서 쓴다. |
| `airang/assistant/agent.py` | `_context()`를 `review_context()`로 이름을 바꾼다. |

```python
class ApprovalChecker:
    def __init__(self, deps: AssistantDeps):
        self._deps = deps

    def check(self, interrupt, state, now: datetime, thread_id: str,
              ask_candidates: bool) -> tuple[str | None, Question | None]:
        ...  # Assistant._check_question() 본문을 그대로 옮긴다

    def source(self, approval: ApprovalRequest) -> str | None:
        ...  # Assistant._source() 본문을 그대로 옮긴다
```

### Phase 4. 도구 모듈 분리 (Dec-10)

| 파일 | 역할 |
|------|------|
| `airang/assistant/read_tools.py` | 신규. `read_tools(deps, now, log)`가 `get_family_profile`, `list_memories`, `list_candidates`, `check_crowd`, `check_weather`, `search_blog_posts`, `list_crowd_places`를 돌려준다. |
| `airang/assistant/approval_tools.py` | 신규. `approval_tools(deps, now, log)`가 `propose_candidate`, `schedule_departure`, `schedule_alert`를 돌려준다. |
| `airang/assistant/record_tools.py` | 신규. `record_tools(deps, now, log)`가 `stop_alert`, `save_memory`, `mark_weekend_busy`, `mark_visited`, `mark_never_again`, `update_profile`을 돌려준다. |
| `airang/assistant/tools.py` | `AssistantDeps`, `ToolLog`, 상수, `TOOL_ORDER`, `build_tools()`만 남긴다. |

```python
TOOL_ORDER = ("get_family_profile", "list_memories", "list_candidates", "check_crowd", "check_weather",
              "search_blog_posts", "propose_candidate", "schedule_departure", "schedule_alert", "stop_alert",
              "save_memory", "mark_weekend_busy", "mark_visited", "mark_never_again", "list_crowd_places",
              "update_profile")


def build_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    tools = {it.name: it for it in [*read_tools(deps, now, log), *approval_tools(deps, now, log),
                                    *record_tools(deps, now, log)]}
    # 도구 순서는 모델 입력이라 바꾸면 저장한 재생 응답이 맞지 않는다
    return [tools[it] for it in TOOL_ORDER]
```

### Phase 5. ruff (Dec-4)

| 파일 | 역할 |
|------|------|
| `pyproject.toml` | dev 그룹에 `ruff`를 더하고 `[tool.ruff]`에 `line-length = 120`, `[tool.ruff.lint]`에 `extend-select = ["I"]`를 둔다. |
| `airang/assistant/runner.py`, `airang/cli.py` | 람다 대입 2곳(E731)을 `def`로 바꾼다. 이 둘은 Phase 3 뒤의 위치를 기준으로 찾는다. |
| 전체 | `ruff check --fix`로 import를 정렬하고 쓰지 않는 import를 지운다. |

### Phase 6. 잘못된 동작 4개 고치기 (Dec-12, Dec-13, Dec-14, Dec-15)

| 파일 | 역할 |
|------|------|
| `airang/domain.py` | `QuestionNotFoundError(DomainError)`를 더한다. |
| `airang/assistant/runner.py` | `Assistant.answer()`가 `KeyError` 대신 `QuestionNotFoundError`를 낸다. |
| `airang/chat.py` | `ChatSession`이 질문 하나의 답에서 난 `DomainError`를 잡아 문장을 보이고 다음 질문으로 간다. |
| `airang/assistant/approvals.py` | `ApprovalChecker._departure()`가 시각 형식 오류를 `날짜·시각 형식 오류`로 막는다. |
| `airang/assistant/approval_tools.py` | `schedule_departure`가 같은 장소·같은 출발 시각의 예약 알림이 있으면 저장하지 않고 `{장소} 출발 알림은 이미 등록했습니다.`를 돌려준다. |

```python
# ChatSession
def _send_answer(self, question: Question, answer: Answer, later: bool) -> None:
    try:
        result = self._app.answer(question.approval_id, answer, self.now)
    except DomainError as error:
        self._show(str(error))
        return
    self._step(result, later)
```

`_answer()`와 `_answer_all()`의 `self._step(self._app.answer(...))` 두 곳이 `_send_answer()`를 부른다.

```python
# ApprovalChecker._departure()
try:
    departure_at = parse_arrival(args["departure_at"])
    arrival = parse_arrival(args["arrival"])
except ValueError:
    return "날짜·시각 형식 오류", None, ""
```

```python
# schedule_departure
approval = deps.store.find_approved(ApprovalKind.DEPARTURE, normalize_place_name(place_name))
if approval is None:
    return NOT_APPROVED
# 같은 승인으로 두 번 등록하지 않는다
if any(it.place_key == approval.target and it.departure_at == approval.expires_at
       for it in deps.store.list_scheduled_reminders()):
    return f"{place_name} 출발 알림은 이미 등록했습니다."
deps.store.save_reminder(Reminder.schedule(approval))
```

---

## 4. Verification

### 4-0. 회귀

1. [x] `[REGRESSION]` `uv run pytest` 전체 — 테스트 532개가 그대로 통과한다. 재생 장면 13개가 들어 있다. Phase 1~5에서는 테스트의 import 줄 말고는 바꾸지 않는다

### 4-5. Phase 5 ruff

2. [x] `uv run ruff check` — 위반 0개

### 4-6. Phase 6 잘못된 동작 4개 고치기

#### 없는 질문

3. [x] `[NEW]` `tests/test_runner.py` — `"없는 질문에 답하면 도메인 오류로 없는 질문이라고 알린다"`

#### 답이 도메인 규칙에 걸릴 때

4. [x] `[NEW]` `tests/test_chat.py` — `"questions에서 기한이 지난 질문에 답하면 그 이유를 보이고 남은 질문을 이어서 묻는다"`
   - 출발 알림 질문의 출발 시각이 지났고 후보 질문 하나도 열려 있다 → `이미 지난 시각입니다.`가 보이고 후보 질문을 이어서 묻는다

#### 출발 시각 형식

5. [x] `[NEW]` `tests/test_runner.py` — `"출발 시각 형식이 틀린 추천은 묻지 않고 비서에게 형식 오류를 알린다"`
   - `departure_at = "12/19 09:20"` → 질문 없음, 비서에게 `코드 검사로 묻지 않음: 날짜·시각 형식 오류`, 판단은 그대로 나온다

#### 출발 알림 중복

6. [x] `[NEW]` `tests/test_assistant_tools.py` — `"같은 승인으로 출발 알림 도구를 두 번 부르면 한 번만 등록하고 이미 등록했다고 알린다"`

### 수동 확인

정리가 끝난 브랜치에서 `AIRANG_MODE=real uv run python -m airang.cli chat`으로 확인한다.

#### 대화

- [x] 시작 화면이 지금과 같다. 2026-12-17 확인: 정리 뒤 시작 화면은 같았다. 2026-12-16 혼잡도 예시와 참고 줄이 더해졌다.
- [x] "서울숲이랑 어린이대공원 후보에 넣어 줘"를 보내면 체크 목록이 나오고, 체크한 곳만 후보가 된다. 2026-12-17 확인: 체크 목록이 나왔다. 체크한 곳만 후보가 되는 것은 "동두천…" 문장으로 확인했다(2026-12-14-choice-lists 수동 확인).

#### 질문 답

- [x] 출발 시각이 지난 출발 알림 질문은 `/questions` 목록에 나오지 않는다. 2026-12-15 확인: 출발 13:30 질문이 13:50에 다시 연 채팅에서 "답을 기다리는 질문이 없습니다."로 나왔다.
- [x] 같은 질문에 `uv run python -m airang.cli answer 1=등록 --now <출발 시각 뒤>`를 내면 `이미 지난 시각입니다.`가 보이고 1로 끝난다. 출발 알림은 등록되지 않는다.

#### cli

- [x] `uv run python -m airang.cli answer 9999=등록`이 `없는 질문입니다: 9999`를 보이고 1로 끝난다. 2026-12-17 확인.

---

## 5. Prerequisites

- PR #14까지 머지된 `main`에서 시작한다.
- 실제 모드 실행은 하지 않는다. 프롬프트와 도구 입력을 바꾸지 않으므로 재생 장면 테스트로 확인한다.
- 배포 전 작업: 없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 |
|------|----|------|
| 목록 묶음 | 같은 종류 질문 여럿을 한 번에 고르는 단위 | `QuestionList` |
| 승인 질문 검사 | 비서가 부른 승인 도구를 부모에게 물을지 코드가 가리는 일 | `ApprovalChecker.check()` |

---

## 7. Backlog

- 7-1. `domain / application / infra / interface` 계층 패키지로 옮기기 — 출처: Scope Out
- 7-2. `ruff format`으로 저장소 전체 모양 맞추기 — 출처: Scope Out
