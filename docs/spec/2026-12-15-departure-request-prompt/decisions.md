# Decisions

### Dec-1. 후보에 없는 장소로 출발 추천을 요청하면 출발 추천만 묻고 후보 추가 질문은 하지 않음
- 영향도: significant · 출처: ai-suggested
- 문제 — 부모가 장소와 도착 시각을 주며 출발 추천을 요청했는데 그 장소가 후보에 없으면, 비서가 후보 추가 질문을 먼저 하거나 같이 할 수 있다. 2026-12-15 실제 모드 확인에서 4번 중 3번은 후보 질문을 먼저 했다.
- 옵션
  - (A) 출발 추천만 묻는다
  - (B) 출발 추천과 후보 추가 질문을 같이 한다
- 선택 — A
- 근거 — 부모는 출발 시각을 물었으므로 질문을 하나로 줄인다. 출발 추천 승인은 후보 등록을 요구하지 않는다(`ApprovalChecker._departure`).
- 연관 설계 — `airang/assistant/prompt.py` · plan.md Phase 1

### Dec-2. "·"로 이어진 장소 이름은 공식 장소 하나로 봄
- 영향도: local · 출처: ai-suggested
- 문제 — 비서가 "광화문·덕수궁"을 "광화문"과 "덕수궁" 두 곳으로 나눠 후보 질문을 했다. 서울시 장소 목록에는 "광화문·덕수궁", "창덕궁·종묘"처럼 "·"로 이은 공식 이름이 있다.
- 옵션
  - (A) 프롬프트에 "·"로 이어진 이름은 장소 하나라고 적는다
  - (B) 그대로 둔다
- 선택 — A
- 근거 — 나눠 다루면 공식 이름으로 혼잡도를 조회하지 못한다.
- 연관 설계 — `airang/assistant/prompt.py` · plan.md Phase 1

### Dec-3. 재생 장면 다시 녹화·새 장면·통과율 표는 맨 마지막에 하고, 그때까지 이 브랜치는 재생 장면 테스트가 실패한 채로 둠 [SUPERSEDED by Dec-8]
- 영향도: significant · 출처: user-suggested
- 문제 — 재생 모델은 저장한 응답마다 입력 digest를 확인한다(`RecordedChatModel`). digest에 시스템 프롬프트가 들어가서, 프롬프트를 바꾸면 `tests/test_scenarios.py`의 재생 장면 13개가 `ReplayMismatchError`로 실패한다.
- 옵션
  - (A) 프롬프트를 바꾸고 기존 장면 13개만 지금 다시 녹화한다
  - (B) 프롬프트를 바꾸고 다시 녹화는 맨 마지막에 한다. 그때까지 브랜치는 테스트 13개가 실패하고 머지도 미룬다
  - (C) 프롬프트 수정도 맨 마지막에 한다
- 선택 — B
- 근거 — 재생 장면 작업은 맨 마지막에 한 번에 한다.
- 연관 설계 — `fixtures/scenarios/*/llm` · `tests/test_scenarios.py` · plan.md 7. Backlog

### Dec-4. 프롬프트 규칙은 기존 문구 테스트와 같은 방식으로 확인함
- 영향도: local · 출처: ai-selected
- 문제 — 프롬프트 변경을 자동 테스트로 어떻게 고정할지 정해야 했다.
- 옵션
  - (A) `tests/test_agent.py`의 기존 방식대로 프롬프트에 규칙 문구가 들어 있는지 확인한다
  - (B) 재생 장면으로 모델 행동을 확인한다
- 선택 — A
- 근거 — 재생 장면은 Dec-3에 따라 맨 마지막에 한다. 모델이 실제로 따르는지는 수동 확인으로 본다.
- 연관 설계 — Dec-3(전제) · `tests/test_agent.py` · plan.md 4-1

### Dec-5. 재생 장면 테스트가 실패하는 동안 PR은 draft로 올림 [SUPERSEDED by Dec-9]
- 영향도: local · 출처: ai-selected
- 문제 — Dec-3에 따라 이 브랜치는 테스트 13개가 실패한다. PR을 어떤 상태로 올릴지 정해야 했다.
- 옵션
  - (A) draft PR로 올린다
  - (B) 일반 PR로 올린다
- 선택 — A
- 근거 — 다시 녹화 전에는 머지하면 안 되는 상태임을 PR에 드러낸다.
- 연관 설계 — Dec-3(전제)

### Dec-6. 혼잡도 장소 찾기만 띄어쓰기와 함께 "·"도 무시함
- 영향도: local · 출처: ai-suggested
- 문제 — 부모가 "광화문 덕수궁"처럼 "·" 대신 띄어 쓰면 `match_place`가 공식 이름 "광화문·덕수궁"을 찾지 못한다. `normalize_place_name`은 띄어쓰기만 지운다. 서울시 장소 121곳 중 "·"가 든 이름은 13곳이다.
- 옵션
  - (A) `crowd.py`의 `match_place`·`_overlapping`만 "·"를 무시한다
  - (B) `normalize_place_name`이 "·"도 지운다
- 선택 — A
- 근거 — `normalize_place_name`은 후보·승인·알림의 저장 키로도 쓰여서, 바꾸면 이미 저장된 "·" 키를 찾지 못한다. 쉼표와 `/`는 두 곳을 말한 것일 수 있어 무시하지 않는다.
- 연관 설계 — Dec-2(보완) · `airang/tools/crowd.py` · plan.md Phase 2 · 4-2

### Dec-7. 실제 모드 외부 API 응답은 실행 기록 폴더의 `api/`에 저장함
- 영향도: local · 출처: ai-suggested
- 문제 — 실제 모드 `Recorder`가 재생 모드와 같은 `fixtures/api/`에 응답을 저장해서, 실제 모드로 돌릴 때마다 git에 올라간 `fixtures/api/seoul/POI009.json`이 바뀐다.
- 옵션
  - (A) 실제 모드 응답은 `settings.runs_dir / "api"`에 저장한다
  - (B) 실제 모드는 응답을 저장하지 않는다
- 선택 — A
- 근거 — 재생 모드는 지금처럼 `fixtures/api/`만 읽고, 실제로 받은 응답은 실행 기록과 같은 곳에 남는다. `AIRANG_RUNS_DIR`를 임시 폴더로 두면 응답도 그 폴더로 간다.
- 연관 설계 — `airang/app.py` `build_app()` · plan.md Phase 3 · seoul-sample-key plan.md 7-3

### Dec-8. 녹화한 모델 응답과 재생 장면 테스트를 지우고 지금 머지함
- 영향도: significant · 출처: user-suggested
- 문제 — 프롬프트 변경으로 녹화한 모델 응답 12개가 모두 맞지 않는다. Dec-3은 재녹화 전까지 머지를 미뤘다.
- 옵션
  - (A) Dec-3대로 재녹화 뒤에 머지한다
  - (B) 녹화한 모델 응답 `fixtures/scenarios/*/llm/`과 `tests/test_scenarios.py`를 지우고 지금 머지한다
- 선택 — B
- 근거 — 녹화는 맨 마지막에 새로 한다. `tests/test_scenarios.py`는 코드 기능이 아닌 녹화 파일을 검사하는 테스트다. 재생 확인은 `airang.cli scenario` 명령으로 한다. 장면별 `api/`와 `scenario.toml`은 재녹화 입력이라 남긴다.
- 연관 설계 — Dec-3(대체) · `fixtures/scenarios/*/llm/` · `tests/test_scenarios.py` · plan.md Phase 4 · 7-1~7-4
- 변경 히스토리 — Dec-3 대체, 사용자 승인

### Dec-9. PR을 draft에서 일반 PR로 바꿔 머지함
- 영향도: local · 출처: user-suggested
- 문제 — Dec-5는 재생 장면 테스트가 실패하는 동안 PR을 draft로 두었다.
- 옵션
  - (A) draft로 둔다
  - (B) 일반 PR로 바꿔 머지한다
- 선택 — B
- 근거 — Dec-8로 실패하는 테스트가 없어진다.
- 연관 설계 — Dec-8(전제)
- 변경 히스토리 — Dec-5 대체, 사용자 승인
