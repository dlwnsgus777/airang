# Decisions

### Dec-1. T5는 읽기 도구와 판단 검사까지, 쓰기 동작과 승인 멈춤·재개는 T6
- 영향도: foundation · 출처: ai-suggested
- 문제 — spec의 T5와 T6 경계가 쓰기 동작(기억 저장, 후보 추가 요청, 출발 알림 요청)을 어디에 둘지 정하지 않았다.
- 옵션
  - (A) T5는 읽기 도구(프로필, 기억, 후보, 혼잡도, 날씨, 블로그)와 정해진 형식의 판단, 코드 검사까지 한다. 쓰기 도구와 `interrupt_on` 승인 멈춤·재개는 T6에서 한다
  - (B) 승인이 필요 없는 쓰기 도구(기억 저장)까지 T5에 넣는다
- 선택 — A
- 근거 — T5는 판단 품질에 집중하고, 상태를 바꾸는 일은 승인 흐름과 함께 T6에서 한 번에 만든다.
- 연관 설계 — `build_tools()` · plan.md 2 Scope, Phase 3

### Dec-2. Deep Agents 기본 도구는 모두 남김
- 영향도: significant · 출처: user-suggested
- 문제 — `create_deep_agent`는 파일 도구, 할 일 목록(`write_todos`), 하위 에이전트(`task`)를 기본으로 붙인다. 호출마다 토큰을 쓴다.
- 옵션
  - (A) 모두 뺀다
  - (B) 할 일 목록만 남긴다
  - (C) 모두 남기고, 부족하면 그때 뺀다
- 선택 — C
- 근거 — 사용자가 정했다. 토큰과 행동을 실행 기록으로 보고 다시 정한다.
- 연관 설계 — `build_agent()` · plan.md 7-2

### Dec-3. 코드가 판단을 고치면 침묵은 메시지 없이, 혼잡도 근거 제거는 한 줄을 덧붙임
- 영향도: significant · 출처: ai-suggested
- 문제 — 모델 판단이 침묵 조건에 걸리거나 혼잡도 정보가 없는 장소를 근거로 쓰면 코드가 고친다. 고친 뒤 부모에게 보낼 메시지를 정해야 한다.
- 옵션
  - (A) 침묵으로 바꾸면 메시지를 비운다. 혼잡도 근거를 빼면 원래 메시지 끝에 "{장소}은 혼잡도 정보가 없어요."를 덧붙인다. 고친 내용은 모두 기록한다
  - (B) 고친 판단을 모델에게 다시 물어 메시지를 새로 받는다
- 선택 — A
- 근거 — 코드가 고치므로 규칙이 항상 지켜진다. 모델 호출이 늘지 않고 재생 결과가 같다.
- 연관 설계 — `review_judgement()`, `Correction` · plan.md Phase 2 스니핏, 4-5~4-8

### Dec-4. 모델은 `gemini-3.5-flash` [SUPERSEDED by Dec-15]
- 영향도: significant · 출처: ai-suggested
- 문제 — 설정 기본값 `gemini-2.5-flash`는 새 키로 부르면 404 "no longer available to new users"가 난다(2026-12-10 직접 확인).
- 옵션
  - (A) `gemini-3.5-flash` — "안녕" 한 번에 235토큰
  - (B) `gemini-3.5-flash-lite` — 같은 호출에 12토큰
- 선택 — A
- 근거 — 판단 정확성이 심사 25점이다. 토큰이 부족하면 설정 한 줄로 B로 바꾼다.
- 연관 설계 — `airang/config.py`의 `Settings.model` 기본값, `.env.example` · plan.md Phase 4

### Dec-5. 모델 응답은 모델 객체 단위로 저장·재생
- 영향도: foundation · 출처: ai-selected
- 문제 — 재생 모드는 키 없이 같은 판단을 내야 한다. 하위 에이전트(`task`)도 모델을 부르므로, 비서 본체의 미들웨어에서만 가로채면 하위 에이전트 호출이 빠진다.
- 옵션
  - (A) `BaseChatModel`을 감싼 `RecordedChatModel`을 만들어 모든 모델 호출을 순서대로 저장·재생한다
  - (B) 미들웨어 `wrap_model_call`로 비서 본체의 호출만 저장·재생한다
- 선택 — A
- 근거 — 하위 에이전트 호출까지 한 순서로 남는다. 재생과 실제 모드가 같은 모델 클래스를 써서 Deep Agents가 만드는 프롬프트도 같다.
- 연관 설계 — Dec-6, Dec-7 · `airang/assistant/model.py` · plan.md Phase 1

### Dec-6. 모델 응답 기록은 `fixtures/llm/{시나리오}/{순번}.json`에 입력 요약값과 함께 저장
- 영향도: significant · 출처: ai-selected
- 문제 — spec 리스크에 "순서가 맞지 않으면 재생을 멈추고 알린다"가 있다.
- 옵션
  - (A) 응답마다 입력 메시지의 SHA-256 요약값을 함께 저장한다. 재생할 때 요약값이 다르면 `ReplayMismatchError`로 멈춘다
  - (B) 순번만 보고 재생한다
- 선택 — A
- 근거 — 프롬프트나 도구 결과가 바뀌었는데 옛 응답을 재생하는 일을 막는다. 요약값은 메시지 종류와 내용, 도구 호출 이름·인자로 만든다. 메시지 id는 실행마다 달라 넣지 않는다.
- 연관 설계 — Dec-5 · `RecordedChatModel` · plan.md 4-2, 4-3

### Dec-7. 판단 형식은 `ToolStrategy(Judgement)`로 받음
- 영향도: significant · 출처: ai-selected
- 문제 — `response_format`에 클래스만 주면 모델 종류에 따라 제공자 기능과 도구 호출 중 하나가 골라진다. 재생 모델과 Gemini가 다른 방식을 고르면 재생이 어긋난다.
- 옵션
  - (A) `ToolStrategy(Judgement)`로 고정한다
  - (B) 클래스만 넘긴다
- 선택 — A
- 근거 — 실제 모드와 재생 모드가 같은 도구 호출 방식으로 판단을 낸다.
- 연관 설계 — Dec-5 · `build_agent()` · plan.md Phase 4 스니핏

### Dec-8. 모델 호출 상한은 `ModelCallLimitMiddleware(run_limit=max_model_calls, exit_behavior="end")`
- 영향도: significant · 출처: ai-selected
- 문제 — 실행 한 번의 모델 호출 수에 상한이 있어야 하고, 닿으면 멈추고 이유를 남겨야 한다.
- 옵션
  - (A) LangChain의 `ModelCallLimitMiddleware`를 쓴다. 판단 없이 끝나면 `RunResult.stopped_reason`에 "모델 호출 상한 도달"을 남긴다
  - (B) 직접 세는 미들웨어를 만든다
- 선택 — A
- 근거 — 이미 있는 기능이다. 상한에 닿으면 마지막 메시지를 넣고 끝으로 건너뛴다.
- 연관 설계 — `Settings.max_model_calls` · plan.md 4-11

### Dec-9. 비서 코드는 `airang/assistant/` 패키지에 둠
- 영향도: local · 출처: ai-selected
- 문제 — 모델 감싸기, 도구, 판단 검사, 비서 생성을 둘 곳이 없다.
- 옵션
  - (A) `airang/assistant/`에 `model.py`, `judgement.py`, `tools.py`, `agent.py`, `prompt.py`를 둔다
  - (B) `airang/tools/`에 함께 둔다
- 선택 — A
- 근거 — `airang/tools/`는 외부 API를 부르는 일반 함수만 둔다. 비서 쪽은 LangChain에 의존한다.
- 연관 설계 — plan.md 3 구현 대상 파일

### Dec-10. 도구 결과는 실행 기록기 `ToolLog`에 모아 코드 검사에 씀
- 영향도: significant · 출처: ai-selected
- 문제 — 코드가 "혼잡도 정보가 없는 장소를 근거로 썼는지" 판단하려면 이번 실행에서 실제로 받은 혼잡도 결과가 필요하다.
- 옵션
  - (A) 도구가 결과를 `ToolLog`에 쌓고, `review_judgement()`가 판단의 근거와 비교한다
  - (B) 모델이 판단에 적은 혼잡도 단계를 믿는다
- 선택 — A
- 근거 — 모델이 꾸민 근거를 코드가 잡는다. T6의 `runs/` 실행 기록도 이 기록기를 쓴다.
- 연관 설계 — `ToolLog`, `review_judgement()` · plan.md Phase 2, 3

### Dec-11. 프로필이 없는데 추천하면 질문으로 바꾸고 정해진 문장을 보냄
- 영향도: local · 출처: ai-selected
- 문제 — 프로필이 없으면 추천 대신 프로필 질문부터 해야 한다.
- 옵션
  - (A) 판단이 추천이고 프로필이 없으면 행동을 질문으로 바꾸고 메시지를 "먼저 아이 나이와 사는 곳을 알려 주세요."로 바꾼다
  - (B) 침묵으로 바꾼다
- 선택 — A
- 근거 — spec 불변성이 "프로필 질문부터"다. 침묵하면 부모가 다음에 무엇을 할지 모른다.
- 연관 설계 — `review_judgement()` · plan.md 4-6

### Dec-12. 도구는 KST 시각 문자열 `YYYY-MM-DD HH:MM`을 받음
- 영향도: local · 출처: ai-selected
- 문제 — 모델은 시각을 문자열로 넘긴다. T3 도구는 시간대가 붙은 `datetime`만 받는다.
- 옵션
  - (A) 도구가 `YYYY-MM-DD HH:MM`을 받아 KST를 붙인다. 형식이 틀리면 "시각 형식 오류: YYYY-MM-DD HH:MM으로 주세요"를 돌려준다
  - (B) ISO 8601 전체 형식을 받는다
- 선택 — A
- 근거 — 모델이 틀리기 어려운 형식이다. 오류를 문장으로 돌려주면 모델이 고쳐 다시 부른다.
- 연관 설계 — `build_tools()` · plan.md 4-9

### Dec-13. "지금"은 실행 인자로 받아 첫 메시지와 도구에 넘김
- 영향도: significant · 출처: ai-selected
- 문제 — 재생과 테스트는 시나리오 시각을 "지금"으로 써야 한다. 시스템 시계를 읽으면 재생 결과가 바뀐다.
- 옵션
  - (A) `run_agent(message, now, deps)`가 `now`를 받아 부모 메시지 앞에 "지금: 2026-12-12 08:00 (토)"를 붙이고, 도구와 코드 검사에도 같은 값을 넘긴다
  - (B) 시스템 프롬프트에 넣는다
- 선택 — A
- 근거 — spec이 정한 방식이다. 시스템 프롬프트를 고정해 두면 재생 요약값이 시각과 무관하게 같다.
- 연관 설계 — `run_agent()` · plan.md Phase 4

### Dec-14. 저장소 연결을 다른 스레드에서도 쓰게 함
- 영향도: significant · 출처: ai-selected
- 문제 — LangGraph는 동기 도구를 다른 스레드에서 실행한다. `Store`의 `sqlite3.connect(path)`는 만든 스레드에서만 쓸 수 있어, 비서가 `get_profile`·`list_memories`를 부르면 `sqlite3.ProgrammingError`가 난다. T5 Task 7에서 발견했다.
- 옵션
  - (A) `sqlite3.connect(path, check_same_thread=False)`로 연결 하나를 함께 쓴다
  - (B) 도구를 부를 때마다 새 연결을 연다
  - (C) 도구를 비동기로 바꿔 같은 스레드에서 실행한다
- 선택 — A
- 근거 — 한 줄 변경으로 기존 `Store` 메서드와 테스트를 그대로 쓴다. 부모 한 사람이 쓰는 비서라 동시 쓰기가 드물다.
- 연관 설계 — `airang/store.py` `Store.__init__` · plan.md 7-7 · T6 쓰기 도구

### Dec-15. 모델을 OpenAI `gpt-6-luna`로 바꿈
- 영향도: significant · 출처: user-suggested
- 문제 — Gemini 무료 등급은 하루 요청 20회라 QA와 T10 반복 실행을 할 수 없다(2026-12-14 직접 확인). 유료로 바꾸려 했으나 Google 결제 계정의 국가가 미국으로 잡혀 한국 주소를 넣을 수 없었다.
- 옵션
  - (A) Gemini 유료 등급(3.6/3.8 Flash, 1M 토큰당 입력 $0.75, 출력 $3.75)
  - (B) Claude Haiku 5.5(입력 $0.10, 출력 $0.50)
  - (C) OpenAI `gpt-6-luna`(입력 $0.10, 출력 $0.50)
- 선택 — C
- 근거 — 사용자가 GPT로 정했고, 모델은 가장 가성비 좋은 것으로 골랐다. 목록의 OpenAI 저가 모델 중 가장 싸다. 바꾸는 곳은 `build_model()` 한 곳이다.
- 연관 설계 — Dec-4 대체 · `airang/assistant/agent.py` `build_model()`, `airang/config.py` `Settings.openai_api_key`, `.env.example`
- 변경 히스토리 — Dec-4 대체, 사용자 승인
