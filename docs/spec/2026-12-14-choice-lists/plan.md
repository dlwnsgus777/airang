# 고르는 목록과 대화 화면 다듬기

> 비서가 후보와 추천을 여러 곳 내면 부모가 목록에서 고른다. `chat` 화면의 질문 번호와 모드 줄을 정리하고, 혼잡도 지점이 없을 때 가까운 지점을 찾아 알린다.

---

## 1. Context

### 배경

- T10 뒤 `chat`을 직접 써 보며 나온 요청이다.
- 질문 카드의 `질문 7`은 DB 승인 요청 번호라 계속 커진다(Dec-1).
- 시작 화면의 `모드 실제(gpt-6-luna) · 네이버 키 있음`은 부모에게 필요 없다(Dec-2).
- 후보를 여러 곳 제안하면 카드마다 따로 답해야 한다. 추천은 한 곳뿐이라 고를 수 없다(Dec-3, Dec-5).
- "성수동" 혼잡도를 물으면 비서가 121곳 목록을 볼 수 없어 "장소 이름을 알려 주세요"로 끝난다(Dec-10).
- 비서는 한 턴에 승인 도구를 여러 번 부를 수 있고, 코드는 부른 만큼 질문을 만든다(`Assistant._settle()`). 모든 질문에 답해야 최종 판단이 나온다.

### 외부 제약

- 마감은 12/21 20:00이다. T11 제출물과 텔레그램 T7~T9가 남아 있다.
- prompt_toolkit 3.0.53의 `choice()`는 하나만 고른다. 여러 곳 고르기는 `CheckboxList` 위젯으로 만든다(Dec-7).
- PR #13(T10) 브랜치 위에서 작업한다. 시나리오와 재생용 응답을 다시 저장해야 한다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 출발 알림은 한 토요일에 부모가 고른 한 곳만 등록된다. | 출발 시각이 겹친 알림이 둘 이상 온다. | `[사용자확인]` (Dec-5) |
| 후보 추가와 출발 알림은 부모가 고른 곳만 실행된다. 고르지 않은 곳은 [이번엔 패스]다. | 부모가 고르지 않은 장소가 후보가 되거나 알림이 등록된다. | `[문서]` |
| [다시 보지 않기]로 남긴 장소는 다시 묻거나 추천하지 않는다. 대화로 남겨도 같다. | 부모가 싫다고 한 곳을 계속 권한다. | `[문서]` |
| 혼잡도는 121곳 지점의 조회 결과만 근거로 쓴다. 대신 조회한 지점은 그 이름을 함께 알린다. | 다른 곳의 혼잡도를 부모가 물은 곳의 혼잡도로 오해한다. | `[문서]` |

### 기존 패턴

- 질문 답은 `ChatSession._answer()`가 `ask(question, later)`로 받고 `Assistant.answer()`로 보낸다 — `airang/chat.py`
- 카드 화면은 `question_card()`, 선택은 `_choose()`가 `prompt_toolkit.shortcuts.choice()`로 한다 — `airang/chat.py`
- 승인 없이 바로 실행하는 도구는 `stop_alert`가 있다 — `airang/assistant/tools.py`
- 거절은 `Assistant._apply_rejection()`이 후보 상태와 기억을 바꾼다 — `airang/assistant/runner.py`
- 시나리오 답 단계는 `place`에 맞는 열린 질문에 답한다 — `airang/scenario.py`

### 기존 코드의 함정

해당 없음

---

## 2. Scope

- **In**: 카드 번호 빼기, 재생 모드 한 줄, 후보 여러 곳 체크 목록, 추천 한 곳 고르기 목록, `mark_never_again`, `list_crowd_places`, 프롬프트, 시나리오 `rest`, 시나리오 갱신과 재녹화, 결과 표 갱신
- **Out**: 텔레그램 버튼에 같은 목록 붙이기 → 7-1
- **Out**: cli `answer`의 목록 답 → 7-2

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 카드 번호와 시작 화면 줄 | 4-1 통과, 4-0 통과 | done |
| 2 | 다시 보지 않기·지점 목록 도구 | 4-2 통과, 4-0 통과 | done |
| 3 | 고르는 목록 | 4-3 통과, 4-0 통과 | done |
| 4 | 시나리오 `rest` | 4-4 통과, 4-0 통과 | done |
| 5 | 프롬프트, 시나리오 재녹화, 결과 표 | 4-5 통과, 4-0 통과 | done |
| 6 | 지점 안내와 프로필 바꾸기 | 4-6 통과, 4-0 통과 | done |

정비 해당 없음 — 화면 함수, 도구, 시나리오 키를 더하는 것으로 들어간다.

### Phase 1. 카드 번호와 시작 화면 줄 (Dec-1, Dec-2, Dec-11)

| 파일 | 역할 |
|------|------|
| `airang/chat.py` | `question_card()` 제목에서 번호를 뺀다. `welcome_lines()`는 재생 모드일 때만 모드 줄을 넣는다. `_say()`의 답 대기 안내에서 번호를 뺀다(Dec-11). |

```python
def question_card(question: Question) -> str:
    ...
    title = f"╭─ {question.kind}"   # 번호 없음

def _mode_line(settings: Settings) -> str | None:
    return "재생 모드(녹화된 응답)" if settings.mode == "replay" else None
```

### Phase 2. 다시 보지 않기·지점 목록 도구 (Dec-4, Dec-10)

| 파일 | 역할 |
|------|------|
| `airang/assistant/tools.py` | `mark_never_again`, `list_crowd_places` 도구를 더한다. |
| `airang/chat.py` | `TOOL_LABELS`에 두 도구 이름을 더한다. |

```python
@tool
def mark_never_again(place_name: str) -> str:
    """부모가 다시 보지 않겠다고 한 장소를 남긴다. 그 장소는 다시 묻거나 추천하지 않는다. 승인 없이 바로 남긴다."""
    candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
    candidate.never_again()
    deps.store.save_candidate(candidate)
    deps.store.add_memory(f"{candidate.name}은 {Answer.NEVER}", now)
    return f"{candidate.name}은 다시 묻거나 추천하지 않습니다."

@tool
def list_crowd_places() -> str:
    """혼잡도를 조회할 수 있는 서울 실시간 도시데이터 지점 이름을 모두 돌려준다."""
    return ", ".join(it.name for it in deps.places)
```

- 이미 [다시 보지 않기]인 장소도 같은 결과 문장을 돌려준다.
- 기억 문장은 [다시 보지 않기] 버튼과 같은 `"OO은 다시 보지 않기"`다.
- `TOOL_LABELS`: `mark_never_again` → `다시 보지 않기 저장`, `list_crowd_places` → `혼잡도 지점 확인`

### Phase 3. 고르는 목록 (Dec-3, Dec-5, Dec-6, Dec-7, Dec-9)

| 파일 | 역할 |
|------|------|
| `airang/chat.py` | `ChatSession`이 `pick` 함수를 받는다. 같은 종류 질문이 둘 이상이면 목록으로 묻는다. `_pick()` 화면 함수를 더한다. |

**비즈니스 로직**

1. `ChatSession(app, thread_id, now, show, ask, pick)`. `pick(questions, many, later)`는 고른 질문 목록을 돌려준다. [나중에]면 `None`이다.
2. 결과의 질문 중 `후보 추가`가 둘 이상이면 `pick(…, many=True, …)`로 묻는다. 고른 곳은 [추가], 나머지는 [이번엔 패스]로 답한다.
3. `출발 알림`이 둘 이상이면 `pick(…, many=False, …)`로 묻는다. 고른 한 곳은 [등록], 나머지는 [이번엔 패스]다. 아무 곳도 고르지 않으면 모두 [이번엔 패스]다.
4. 하나뿐인 종류와 `일정 알림`은 지금처럼 카드마다 `ask`로 묻는다.
5. `pick`이 `None`이면 그 목록의 질문에 답하지 않고 남긴다.
6. `/questions`와 답을 기다리는 질문 안내(`QuestionsPendingError`)도 같은 규칙으로 묻는다.
7. `_pick()` 화면은 질문마다 `question_card()`를 보인 뒤 목록을 띄운다. 여러 곳은 스페이스로 체크하고 Enter로 확정한다. 한 곳은 `choice()`로 고르고 `[고르지 않음]`을 둔다. `later`면 `[나중에]`를 둔다.

**코드 스니핏**

```python
def _answer_all(self, questions: list[Question], later: bool) -> None:
    rest = list(questions)
    for kind, many, yes in ((ApprovalKind.CANDIDATE_ADD, True, Answer.ADD),
                            (ApprovalKind.DEPARTURE, False, Answer.REGISTER)):
        same = [it for it in questions if it.kind == kind]
        if len(same) < 2:
            continue
        rest = [it for it in rest if it.kind != kind]
        chosen = self._pick(same, many, later)
        if chosen is None:
            continue
        for it in same:
            answer = yes if it in chosen else Answer.PASS
            self._step(self._app.answer(it.approval_id, answer, self.now), later)
    for it in rest:
        self._answer(it, later)
```

`_step()`, `_questions()`, `_say()`의 질문 반복은 `_answer_all()`을 부른다.

### Phase 4. 시나리오 `rest` (Dec-8)

| 파일 | 역할 |
|------|------|
| `airang/scenario.py` | 답 단계에 `rest`를 더한다. `place`에 맞는 질문에 답한 뒤 나머지 열린 질문에 `rest` 답을 한다. |

- `rest` 값이 `Answer`의 값이 아니면 `ScenarioError`다.
- `rest`가 없으면 지금처럼 `place`에 맞는 질문에만 답한다.

### Phase 5. 프롬프트, 시나리오 재녹화, 결과 표

| 파일 | 역할 |
|------|------|
| `airang/assistant/prompt.py` | 추천 2~3곳, 다시 보지 않기, 지점 목록 규칙을 더한다. |
| `fixtures/scenarios/*/scenario.toml` | 추천 답 단계에 `rest`를 넣고, 기억 장면의 다시 보지 않기를 대화로 바꾼다. |
| `fixtures/scenarios/choice/` | 신규. 붐비지 않는 후보 두 곳 중 부모가 한 곳을 고르는 장면이다. |
| `fixtures/scenarios/crowd-place/` | 신규. "성수동 오후 3시에 사람 많아요?" 장면이다. |
| `docs/scenario-report.md` | 실제 모드 5회 결과로 바꾼다. |

**프롬프트에 더하는 규칙**

```
토요일 추천에서 붐비지 않는 곳이 둘 이상이면 2~3곳을 schedule_departure로 한 턴에 함께 묻는다. 부모가 그중 한 곳을 고른다.
부모가 어떤 장소를 다시 보지 않겠다고 하면 mark_never_again으로 남긴다.
check_crowd가 "혼잡도 정보 없음"을 돌려주면 list_crowd_places에서 가까운 지점을 골라 조회하고, 대신 조회한 지점 이름을 함께 알린다.
```

**장면 갱신**

| 장면 | 바꾸는 것 |
|------|-----------|
| `action` | [등록] 단계에 `place = "서울숲"`, `rest = "이번엔 패스"` |
| `choice` | 서울숲·어린이대공원 모두 오전 여유 → 추천 `expect` 출발 알림 → [등록] `place = "어린이대공원"`, `rest = "이번엔 패스"` → 12:00 `notified` 어린이대공원 |
| `memory` | 12/19 추천에 모두 [이번엔 패스] → 12/20 "서울숲은 이제 다시 안 갈래요." `called` mark_never_again → 12/26 추천 `avoid` 서울숲·키즈카페 |
| `crowd-place` | 토 13:00 "성수동 오후 3시에 사람 많아요?" → `답변`·`출발 알림`, `called` list_crowd_places·check_crowd |

**진행 순서**

1. 프롬프트와 장면을 바꾼 뒤 `--real 5`로 돌려 실패 회차의 실행 기록을 읽는다.
2. 모두 통과하면 `--real 1 --record`로 재생용 응답을 다시 저장한다.
3. `docs/scenario-report.md`를 새 결과로 바꾼다.

### Phase 6. 지점 안내와 프로필 바꾸기 (Dec-12, Dec-13, Dec-14)

| 파일 | 역할 |
|------|------|
| `airang/chat.py` | `/지점 [단어]` 명령과 `HELP` 줄, `TOOL_LABELS`의 `update_profile`을 더한다. |
| `airang/assistant/runner.py` | `Assistant.crowd_places()`가 지점 목록을 돌려준다. |
| `airang/assistant/tools.py` | `update_profile` 도구를 더한다. |
| `airang/assistant/prompt.py` | 지점 질문, 근처 지점 2~3곳, 프로필 바꾸기 규칙을 더한다. |

**비즈니스 로직**

1. `/지점`은 `혼잡도를 볼 수 있는 곳 121곳` 줄과 지점 이름을 쉼표로 이어 보인다. 한 줄은 `CARD_WIDTH`를 넘지 않는다.
2. `/지점 성수`는 띄어쓰기를 무시하고 `성수`가 든 지점만 보인다. 없으면 `"성수"가 든 지점이 없습니다. /지점으로 전체 목록을 보세요.`를 보인다.
3. `update_profile(region, has_car, preference)`는 넘긴 항목만 바꾼다. 빈 문자열과 `None`은 그대로 둔다.
4. 프로필이 없으면 `프로필 없음`을 돌려주고 아무것도 저장하지 않는다.
5. 결과는 바뀐 항목을 적은 한 문장이다. 예: `사는 곳을 인천 연수구로 바꿨습니다.`

```python
@tool
def update_profile(region: str = "", has_car: bool | None = None, preference: str = "") -> str:
    """부모가 이사했거나 차가 생기거나 없어졌거나 선호가 바뀌었다고 하면 가족 프로필을 바꾼다. 승인 없이 바로 바꾼다.
    바꿀 항목만 넘긴다."""
    profile = deps.store.get_profile()
    if profile is None:
        return "프로필 없음"
    changes = {}
    if region.strip():
        changes["region"] = region.strip()
    if has_car is not None:
        changes["has_car"] = has_car
    if preference.strip():
        changes["preference"] = preference.strip()
    if not changes:
        return "바꿀 항목이 없습니다."
    deps.store.save_profile(replace(profile, **changes))
    return " ".join(PROFILE_CHANGED[key](value) for key, value in changes.items())
```

---

## 4. Verification

### 4-0. 회귀

1. [x] `[REGRESSION]` `uv run pytest` 전체 — 기존 테스트 509개가 그대로 통과한다(전체 532개 통과). 기대값을 바꾼 테스트는 PR에 적는다

### 4-1. Phase 1 카드 번호와 시작 화면 줄

2. [x] `[NEW]` `tests/test_chat.py` — `"질문 카드는 번호 없이 종류 제목 아래에 장소와 문장 줄을 테두리로 묶는다"`. 후보 카드 제목 테스트의 기대값에서도 번호를 뺀다
3. [x] `[NEW]` `tests/test_chat.py` — `"시작 화면은 재생 모드일 때만 재생 모드 줄을 보이고 네이버 키 여부는 보이지 않는다"`
   - 실제 모드 → `재생 모드`도 `네이버 키`도 없다
   - 재생 모드 → `재생 모드(녹화된 응답)`이 있다
3-1. [x] `[REGRESSION]` `tests/test_chat.py` — 답을 기다리는 질문 테스트의 안내 기대값을 `먼저 답을 기다리는 질문에 답해 주세요.`로 바꾼다

### 4-2. Phase 2 다시 보지 않기·지점 목록 도구

4. [x] `[NEW]` `tests/test_assistant_tools.py` — `"부모가 다시 보지 않겠다고 한 장소는 승인 없이 다시 보지 않기가 되고 기억에 남는다"`
   - 후보인 장소, 처음 듣는 장소, 이미 다시 보지 않기인 장소 → 모두 다시 보지 않기, 추천할 수 있는 후보에서 빠진다
5. [x] `[NEW]` `tests/test_assistant_tools.py` — `"혼잡도 지점 목록은 조회할 수 있는 지점 이름을 모두 돌려준다"`
6. [x] `[NEW]` `tests/test_chat.py` — 진행 줄 테스트에 두 도구의 한국어 이름 경우를 더한다

### 4-3. Phase 3 고르는 목록

7. [x] `[NEW]` `tests/test_chat.py` — `"후보 질문이 둘 이상이면 목록에서 고른 곳은 추가하고 나머지는 이번엔 패스한다"`
8. [x] `[NEW]` `tests/test_chat.py` — `"출발 알림 질문이 둘 이상이면 한 곳만 골라 등록하고 나머지는 이번엔 패스하며 고르지 않으면 모두 이번엔 패스한다"`
9. [x] `[NEW]` `tests/test_chat.py` — `"같은 종류 질문이 하나뿐이면 목록 없이 카드로 묻는다"`
10. [x] `[NEW]` `tests/test_chat.py` — `"목록에서 나중에를 고르면 그 질문들에 답하지 않고 남긴다"`

### 4-4. Phase 4 시나리오 `rest`

11. [x] `[NEW]` `tests/test_scenario.py` — `"답 단계에 rest가 있으면 place에 맞는 질문에 답한 뒤 나머지 열린 질문에 rest 답을 한다"`
12. [x] `[NEW]` `tests/test_scenario.py` — 형식 오류 테스트에 `rest = "좋아요"` 경우를 더한다

### 4-5. Phase 5 프롬프트, 시나리오 재녹화, 결과 표

13. [x] `[NEW]` `tests/test_agent.py` — `"시스템 프롬프트는 추천 여러 곳, 다시 보지 않기, 가까운 혼잡도 지점 규칙을 안내한다"`
14. [x] `[REGRESSION]` `tests/test_scenarios.py` — 다시 저장한 장면 12개가 키 없이 재생하면 모두 통과한다
15. [x] `docs/scenario-report.md`가 새 실제 모드 5회 결과다

### 4-6. Phase 6 지점 안내와 프로필 바꾸기

16. [x] `[NEW]` `tests/test_chat.py` — `"지점 명령은 혼잡도를 볼 수 있는 곳을 모두 보이고 단어를 붙이면 그 단어가 든 지점만 보인다"`
   - `/지점` → 121곳 줄과 `성수카페거리`
   - `/지점 성수` → `성수카페거리`만
   - `/지점 없는곳` → 없다는 안내
17. [x] `[NEW]` `tests/test_assistant_tools.py` — `"프로필 바꾸기는 넘긴 항목만 승인 없이 바꾸고 바뀐 항목을 알린다"`
   - 사는 곳만 → 사는 곳만 바뀌고 차 여부·아이는 그대로
   - 차 여부 거짓 → 차 없음
   - 아무 항목도 없음 → `바꿀 항목이 없습니다.`, 그대로
18. [x] `[NEW]` `tests/test_assistant_tools.py` — `"프로필이 없으면 프로필 바꾸기는 프로필 없음을 돌려주고 저장하지 않는다"`
19. [x] `[NEW]` `tests/test_agent.py` — 프롬프트 테스트에 `update_profile`, `근처 지점` 경우를 더한다
20. [x] `[NEW]` `tests/test_chat.py` — 진행 줄 테스트에 `update_profile` 경우를 더한다

### 수동 확인

`chat`을 실제 모드(`AIRANG_MODE=real`)로 띄워 확인한다.

#### 화면

- [x] 시작 화면에 모드·네이버 키 줄이 없다. 재생 모드로 띄우면 `재생 모드(녹화된 응답)`이 보인다. 2026-12-17 확인.
- [x] 질문 카드 제목에 번호가 없다. 2026-12-17 확인.

#### 목록

- [x] "동두천에 아이랑 갈 만한 곳 후보로 몇 곳 넣어 줘"를 보내 후보 질문이 둘 이상 나오면, 스페이스로 체크하는 목록이 나온다. 체크한 곳만 후보가 된다. 2026-12-17 확인: 세 곳 중 체크한 놀자숲·소요산만 `추가됨`이 됐다.
- [x] 후보를 두 곳 넣고 `/run recommend`를 하면 추천 목록이 나온다. 한 곳을 고르면 그곳의 출발 알림만 등록된다. 2026-12-17 확인: 국립중앙박물관을 고르자 출발 알림이 그곳 하나만 저장됐다.

#### 대화

- [x] "서울숲은 이제 다시 안 갈래요."를 보내면 `· 다시 보지 않기 저장 중…`이 보이고, 다음 추천에 서울숲이 나오지 않는다. 2026-12-17 확인: 다음 주 추천의 후보 목록에 서울숲이 없었다.
- [x] "나 인천 연수구로 이사했어"를 보내면 `· 가족 프로필 바꾸기 중…`이 보이고, 다시 띄운 시작 화면의 사는 곳이 `인천 연수구`다. 2026-12-17 확인.
- [x] `/지점 성수`를 입력하면 `성수카페거리`가 보인다. 2026-12-17 확인.
- [x] "성수동 오후에 사람 많아요?"를 보내면 가까운 지점(예: 성수카페거리)의 혼잡도와 그 지점 이름을 알려 준다. 2026-12-17 확인: 날짜를 되물은 뒤 "내일 오후 3시 성수카페거리 혼잡도는 예측 범위 밖"이라고 답했다.

---

## 5. Prerequisites

- PR #13(T10)이 먼저 머지돼야 한다. 이 브랜치는 그 위에서 만든다.
- 실제 모드 실행에는 OpenAI 키와 선불 잔액이 필요하다. 5회 비용은 약 $0.15다.
- 배포 전 작업: 없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 |
|------|----|------|
| 고르는 목록 | 같은 종류 질문 여럿을 한 화면에서 고르는 것 | `_answer_all()`, `_pick()` |
| 혼잡도 지점 | 서울 실시간 도시데이터 121곳 | `list_crowd_places`, `fixtures/seoul_places.csv` |

---

## 7. Backlog

- 7-1. 텔레그램(T8) 버튼에도 여러 곳 고르기를 붙인다 — 출처: Scope Out
- 7-2. cli `answer`로 목록 질문에 한 번에 답한다 — 출처: Scope Out
