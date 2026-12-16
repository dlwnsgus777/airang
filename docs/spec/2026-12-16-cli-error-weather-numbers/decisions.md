# Decisions

### Dec-1. CLI는 모델 호출 실패를 채팅과 같은 한 줄로 알리고 exit 1로 끝낸다
- 영향도: local · 출처: ai-suggested
- 문제: 모델 호출이 시간 초과나 한도 초과로 실패하면 CLI가 오류 기록(traceback)을 그대로 찍는다. 채팅은 한 줄로 알린다.
- 옵션:
  - (A) 명령마다 따로 잡는다
  - (B) `main`에서 `ModelRateLimitError`, `ModelError`를 한 번에 잡는다
- 선택: (B). 문구는 채팅과 같다.
- 근거: 모델을 부르는 명령(message, notice, run, answer, tick)이 모두 `main`을 지난다.
- 변경 히스토리 — 사용자 승인("1,4 번 수정해", 2026-12-16)
- 연관 설계: `airang/cli.py` `main`, plan.md Phase 2

### Dec-2. 오류 요약 함수 `_summary`를 `error_summary`로 공개한다
- 영향도: local · 출처: ai-selected
- 문제: CLI도 채팅의 오류 한 줄 요약을 써야 한다. 함수가 `chat.py`의 비공개 함수다.
- 옵션:
  - (A) CLI에 같은 함수를 하나 더 만든다
  - (B) 이름을 공개 함수로 바꿔 함께 쓴다
- 선택: (B). 동작 변경이 없어 `refactor` 커밋으로 먼저 나눈다.
- 근거: 같은 문구를 두 곳에서 따로 고치지 않게 한다.
- 연관 설계: `airang/chat.py` `error_summary`, plan.md Phase 1

### Dec-3. 부모가 날씨를 묻지 않으면 답변에 기온·강수확률 숫자를 쓰지 않는다
- 영향도: local · 출처: ai-suggested
- 문제: 수요일 탐색 답변에 날씨 숫자가 들어간다. 숫자를 빼는 규칙은 추천 문장에만 있다.
- 옵션:
  - (A) 그대로 둔다
  - (B) 시스템 프롬프트에 규칙을 더한다
  - (C) (B)에 더해 탐색 지시문에도 적는다
- 선택: (C)
- 근거: (B)만 넣고 실제 모드로 돌렸을 때 탐색 답변에 숫자가 그대로 나왔다. 탐색 지시문의 "날씨를 먼저 보고"를 날씨를 알려 달라는 뜻으로 받아들인 것으로 보인다.
- 변경 히스토리 — 사용자 승인("1,4 번 수정해", 2026-12-16)
- 연관 설계: `airang/assistant/prompt.py`, `airang/assistant/runner.py` `SEARCH_MESSAGE`, plan.md Phase 3
