# 알림장 (T12b)

> 알림장 문장을 넣으면 비서가 준비물 목록을 보이고, 날짜가 있는 항목은 T12a의 일정 알림 등록을 묻는다.

---

## 1. Context

### 배경

- 어린이집·유치원은 알림장으로 준비물과 일정을 알린다.
- 부모는 알림장을 읽고 날짜마다 챙길 것을 따로 기억해야 한다.
- T12a에서 일정 알림 도구 `schedule_alert`와 [등록] / [이번엔 패스] 질문을 만들었다.
- 비서는 한 턴에 승인 도구를 여러 번 부를 수 있고, 코드는 부른 만큼 질문을 만든다(`Assistant._settle()`).
- 질문이 남아 있으면 비서의 최종 판단은 나오지 않는다. 모든 질문에 답한 뒤 판단이 나온다.

### 외부 제약

- spec 크기는 S이고 일정은 12/16 하루다.
- T12a의 알림 시각 규칙과 일정 알림 질문은 바꾸지 않는다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 일정 알림은 부모가 [등록]을 누른 뒤에만 저장된다. 알림장에서 나온 항목도 같다. | 부모가 모르는 알림이 나간다. | `[문서]` |
| 날짜가 없는 준비물은 목록에만 적고 알림을 묻지 않는다. | 보내는 날이 없는 알림을 등록하려다 형식 오류나 엉뚱한 날짜의 알림이 생긴다. | `[사용자확인]` |
| 비어 있는 알림장은 비서에게 보내지 않는다. | 빈 메시지로 모델 호출 한도를 쓴다. | `[코드추론]` |

### 기존 패턴

- 부모 메시지는 `Assistant.say()`(chat)와 `Assistant.start()`(cli `message`)로 보낸다 — `airang/assistant/runner.py`
- 모델에 가는 메시지는 `user_text()`가 `지금:` 줄을 붙인다 — `airang/assistant/agent.py`
- chat 명령은 `ChatSession.handle()`이 줄 단위로 가른다 — `airang/chat.py`
- cli 명령은 `_parser()`의 하위 명령과 `COMMANDS` 사전으로 연결한다. 결과는 `_print_step()`으로 출력한다 — `airang/cli.py`
- 비서 행동 규칙은 `SYSTEM_PROMPT` 한 줄씩 더한다 — `airang/assistant/prompt.py`

### 기존 코드의 함정

해당 없음

---

## 2. Scope

- **In**: `chat`의 `/알림장` 명령, `cli.py notice <파일>` 명령, `notice_message()`, 알림장 프롬프트 두 줄, 알림장 예시 파일 `fixtures/notices/2026-12-17.txt`
- **Out**: 날짜 없는 준비물의 매일 알림 → 7-1
- **Out**: 알림장 사진 읽기 → 7-2
- **Out**: 진행 줄에 `schedule_alert`, `stop_alert` 이름 붙이기 → 7-3

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 알림장 입력 | 4-1 통과, 4-0 통과 | done |
| 2 | 알림장 프롬프트와 질문 흐름 | 4-2 통과, 4-0 통과 | done |

정비 해당 없음 — 명령 하나, 함수 하나, 프롬프트 두 줄을 더하는 것으로 들어간다.

### Phase 1. 알림장 입력

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/agent.py` | `NOTICE_EMPTY`, `notice_message()`를 둔다. chat과 cli가 같은 메시지를 만든다(Dec-4). |
| `airang/chat.py` | `/알림장` 명령과 줄 모으기, `HELP` 한 줄을 더한다(Dec-1). |
| `airang/cli.py` | `notice` 하위 명령과 `_notice()`를 더한다(Dec-1). |
| `fixtures/notices/2026-12-17.txt` | 수동 확인용 알림장 예시다. |

**비즈니스 로직**

1. `notice_message(text)`는 앞뒤 빈칸을 뺀 알림장 앞에 `알림장:` 줄을 붙인다.
2. chat에서 `/알림장`을 입력하면 안내 문장을 보이고 줄 모으기를 시작한다.
3. 줄 모으기 중에는 빈 줄이 올 때까지 들어온 줄을 모은다. 한 번에 여러 줄이 들어온 줄도 그대로 모은다.
4. 빈 줄이 오면 모은 줄을 줄바꿈으로 이어 `notice_message()`로 만들고 `_say()`로 보낸다.
5. 모은 줄이 없으면 비서를 부르지 않고 `NOTICE_EMPTY`를 보인다(Dec-5).
6. 줄 모으기 중에도 `/quit`은 대화를 끝낸다.
7. `cli.py notice <파일>`은 파일을 UTF-8로 읽어 `notice_message()`로 만들고 `Assistant.start()`로 보낸다. 대화 번호 이름은 `notice`다.
8. 파일이 없거나 비어 있으면 비서를 부르지 않고 이유를 출력하고 1을 돌려준다(Dec-5).

**코드 스니핏**

```python
# airang/assistant/agent.py
NOTICE_EMPTY = "알림장이 비어 있습니다."


def notice_message(text: str) -> str:
    return f"알림장:\n{text.strip()}"
```

```python
# airang/chat.py
NOTICE_GUIDE = "알림장을 붙여 넣고 빈 줄에서 Enter를 누르세요."

HELP = "\n".join([
    ...,
    "/알림장                알림장을 붙여 넣어 준비물과 일정 알림을 받는다",
    ...,
])


class ChatSession:
    def __init__(self, app, thread_id, now, show, ask):
        ...
        self._notice: list[str] | None = None

    def handle(self, line: str) -> bool:
        line = line.strip()
        if line == "/quit":
            return False
        try:
            if self._notice is not None:
                self._collect(line)
            elif line == "/help":
                ...
            elif line == "/알림장":
                self._notice = []
                self._show(NOTICE_GUIDE)
            ...
        except ...:  # 기존 예외 처리 그대로
            ...
        return True

    def _collect(self, line: str) -> None:
        if line:
            self._notice.append(line)
            return
        text = "\n".join(self._notice)
        self._notice = None
        if not text:
            self._show(NOTICE_EMPTY)
            return
        self._say(notice_message(text))
```

`_collect()`는 `handle()`의 `try` 안에서 불리므로 모델 오류 처리를 그대로 거친다.

```python
# airang/cli.py
def _notice(app: Assistant, args, now: datetime) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
    except OSError:
        print(f"알림장 파일을 찾지 못했습니다: {args.file}")
        return 1
    if not text.strip():
        print(NOTICE_EMPTY)
        return 1
    _print_step(app.start(notice_message(text), now, app.new_thread_id(now, "notice")))
    return 0

# _parser()
notice = commands.add_parser("notice")
notice.add_argument("file", type=Path)
notice.add_argument("--now")
```

### Phase 2. 알림장 프롬프트와 질문 흐름

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/prompt.py` | 알림장을 읽는 규칙 두 줄을 더한다(Dec-2, Dec-3). |

**비즈니스 로직**

1. `알림장:`으로 시작하는 메시지는 어린이집·유치원 알림장이다.
2. 비서는 준비물과 일정을 답변 문장에 `- `로 시작하는 목록으로 적는다.
3. 날짜가 있는 항목은 항목마다 `schedule_alert`를 한 턴에 함께 부른다.
4. 날짜가 없는 항목은 목록에만 적고 알림을 묻지 않는다.
5. 질문 카드가 먼저 나오고, 모든 질문에 답하면 목록이 담긴 답변이 나온다(Dec-6).

**코드 스니핏**

```python
# airang/assistant/prompt.py — "부모가 그만 챙겨도 된다고 하면 stop_alert로 멈춘다." 다음
'메시지가 "알림장:"으로 시작하면 어린이집·유치원 알림장이다. 준비물과 일정을 답변 문장에 "- "로 시작하는 목록으로 적는다.\n'
"알림장에서 날짜가 있는 항목은 항목마다 schedule_alert를 한 턴에 함께 부른다. 날짜가 없는 항목은 목록에만 적고 알림을 묻지 않는다.\n"
```

---

## 4. Verification

### 4-0. 회귀

1. [x] `[REGRESSION]` `uv run pytest` 전체 — 기존 테스트 438개가 그대로 통과한다
2. [x] `[REGRESSION]` `tests/test_runner.py` — `"비서가 세 곳을 한 번에 물으면 질문 세 개로 멈추고 세 곳 모두 제안됨으로 남는다"`
3. [x] `[REGRESSION]` `tests/test_runner.py` — `"남은 질문에 모두 답하면 열린 질문이 없고 판단이 나온다"`

### 4-1. Phase 1 알림장 입력

#### 알림장 메시지

4. [x] `[NEW]` `tests/test_agent.py` — `"알림장 메시지는 앞뒤 빈칸을 뺀 알림장 앞에 알림장 표시 줄을 붙인다"`

#### chat `/알림장`

5. [x] `[NEW]` `tests/test_chat.py` — `"알림장 명령 뒤 빈 줄까지 들어온 줄은 알림장 표시와 함께 한 메시지로 비서에게 간다"`
   - 줄을 하나씩 넣은 경우: `/알림장`, `내일 체육복`, `금요일 낮잠 이불`, `` → 비서가 받은 메시지 끝이 `알림장:\n내일 체육복\n금요일 낮잠 이불`
   - 여러 줄이 한 번에 들어온 경우: `/알림장`, `내일 체육복\n금요일 낮잠 이불`, `` → 같은 메시지
6. [x] `[NEW]` `tests/test_chat.py` — `"알림장에 아무것도 넣지 않고 빈 줄을 누르면 비서를 부르지 않고 비어 있다고 알린다"`
7. [x] `[NEW]` `tests/test_chat.py` — `"알림장을 모으는 중에도 quit은 대화를 끝낸다"`

#### cli `notice`

8. [x] `[NEW]` `tests/test_cli.py` — `"notice 명령은 알림장 파일 내용을 알림장 표시와 함께 비서에게 보내고 결과를 출력한다"`
9. [x] `[NEW]` `tests/test_cli.py` — `"알림장 파일이 없거나 비어 있으면 notice 명령은 비서를 부르지 않고 이유를 출력하고 종료 코드 1로 끝난다"`

### 4-2. Phase 2 알림장 프롬프트와 질문 흐름

#### 알림장 질문 흐름

10. [x] `[NEW]` `tests/test_chat.py` — `"알림장에 날짜가 있는 항목이 둘이면 일정 알림 질문 두 개를 묻고 다 답하면 준비물 목록 답변이 보인다"` (Dec-7)
    - 가짜 모델이 `schedule_alert`를 두 번(체육복 12-22, 낮잠 이불 매주 12-18) 부른 뒤, 답한 다음 `- 체육복`, `- 낮잠 이불`, `- 개인 컵` 목록 답변을 낸다
    - [등록], [이번엔 패스] 순서로 답하면 체육복 알림만 저장된다

#### 프롬프트

11. [x] `[NEW]` `tests/test_agent.py` — `"시스템 프롬프트는 알림장 표시로 시작하는 메시지에서 준비물 목록을 쓰고 날짜가 있는 항목만 일정 알림으로 묻게 안내한다"`
    - `SYSTEM_PROMPT`에 `"알림장:"`, `"목록"`, `"schedule_alert"`, `"날짜가 없는 항목"`이 들어 있다

### 수동 확인

`chat`과 cli에서 실제 Gemini 모드로 확인한다. 지금 시각은 `--now "2026-12-17 18:00"`(목)으로 맞춘다.

#### chat `/알림장`

- [x] `/알림장`을 입력하면 `알림장을 붙여 넣고 빈 줄에서 Enter를 누르세요.`가 나온다. 2026-12-17 확인.
- [x] `fixtures/notices/2026-12-17.txt` 내용을 붙여 넣고 빈 줄에서 Enter를 누르면 `일정 알림` 질문 카드가 날짜 있는 항목 수만큼 나온다. `개인 컵` 카드는 나오지 않는다. 2026-12-17 확인: 빨간 옷·체육복·낮잠 이불 카드 3장이 하나씩 나왔다.
- [x] 카드에 모두 답하면 `- `로 시작하는 준비물 목록 답변이 나온다. 목록에 `개인 컵`이 있다. 2026-12-17 확인.
- [x] `/알림장` 뒤 바로 빈 줄을 누르면 `알림장이 비어 있습니다.`가 나오고 비서를 부르지 않는다. 2026-12-17 확인.

#### cli `notice`

- [x] `uv run python -m airang.cli notice fixtures/notices/2026-12-17.txt --now "2026-12-17 18:00"`을 실행하면 질문 번호와 `일정 알림` 질문 줄이 나온다. 2026-12-17 확인: `[질문 1]`~`[질문 3]`이 나왔다.
- [x] `notice 없는파일.txt`를 실행하면 `알림장 파일을 찾지 못했습니다: 없는파일.txt`가 나오고 종료 코드가 1이다.

---

## 5. Prerequisites

- T12a(일정 알림)가 main에 머지돼 있다.
- 수동 확인에는 Gemini 키와 남은 하루 요청 한도가 필요하다.
- 배포 전 작업: 없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 |
|------|----|------|
| 알림장 | 어린이집·유치원이 보내는 준비물·일정 안내 글 | `notice_message()`, `/알림장`, `notice` |
| 알림장 표시 | 비서에게 가는 메시지 첫 줄 `알림장:` | `notice_message()` |

---

## 7. Backlog

- 7-1. 날짜가 없는 준비물(예: 매일 개인 컵)을 매일 알림으로 등록한다 — 출처: Scope Out, Dec-3
- 7-2. 알림장 사진을 읽어 같은 흐름에 넣는다 — 출처: Scope Out
- 7-3. `chat` 진행 줄 이름표(`TOOL_LABELS`)에 `schedule_alert`, `stop_alert`가 없어 도구 이름이 그대로 보인다 — 출처: Scope Out, Step 1 코드 확인
