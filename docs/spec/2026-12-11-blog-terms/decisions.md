# Decisions

### Dec-1. 블로그 검색결과는 비서에게 주지 않고 부모 화면에 그대로 보여 줌
- 영향도: foundation · 출처: user-suggested
- 문제 — 네이버 검색 API 특약 2.3(2026-09-07 시행)은 검색 데이터를 AI에 입력하는 것을 금지한다. 지금 `search_blog_posts`는 글 10개를 비서에게 돌려준다.
- 옵션
  - (A) 결과는 코드가 부모에게 출처 표시·원문 링크와 함께 가공 없이 보여 주고, 비서에게는 "보여 줬음"만 돌려준다
  - (B) 블로그 검색을 뺀다
  - (C) 다른 검색 출처(Tavily, Gemini 검색 그라운딩)로 바꾼다
- 선택 — A
- 근거 — 부모가 후기를 직접 읽고 장소를 고른다. 약관 2.2가 허용하는 쓰임새다. 무료이고 국내 육아 후기가 가장 많다.
- 연관 설계 — `airang/assistant/tools.py`, `airang/assistant/runner.py`, `airang/chat.py`, `airang/cli.py` · plan.md Phase 2, Phase 3

### Dec-2. 수요일 정기 탐색은 블로그 결과를 보여 주고 끝냄
- 영향도: significant · 출처: ai-suggested
- 문제 — 정기 탐색은 비서가 블로그를 읽고 후보를 묻게 되어 있다. Dec-1 뒤로는 비서가 블로그를 볼 수 없다.
- 옵션
  - (A) 탐색은 "{사는 곳} 아이랑 갈만한곳" 결과를 부모에게 보여 주고 가 보고 싶은 곳을 말해 달라고 한다. 후보 질문은 하지 않는다
  - (B) 비서가 서울 공식 장소 목록에서 골라 후보로 묻는다
- 선택 — A
- 근거 — 부모가 후기를 보고 고르는 흐름과 맞는다. 블로그를 안 본 비서가 고른 후보는 근거가 약하다.
- 연관 설계 — Dec-1 · `Assistant.scheduled()`, `SEARCH_MESSAGE` · plan.md Phase 2

### Dec-3. 재생 모드는 직접 쓴 예시 글을 "예시 데이터"로 보여 줌
- 영향도: significant · 출처: ai-suggested
- 문제 — 약관 2.3이 검색 데이터 저장을 금지해서 블로그 응답을 녹화할 수 없다. 재생 모드에서 블로그 흐름이 끊긴다.
- 옵션
  - (A) 재생 모드는 블로그를 "확인 불가"로 둔다
  - (B) 재생 모드는 검색어로 만든 예시 글 3개를 "예시 데이터(재생 모드)"로 보여 준다
- 선택 — B
- 근거 — 키 없이 돌리는 심사위원도 블로그를 보여 주고 부모가 고르는 흐름 전체를 본다. 네이버 데이터가 아니라고 표시해서 가짜 기록으로 보이지 않는다.
- 연관 설계 — Dec-4 · `search_blog()`, `BlogResult.is_example` · plan.md Phase 1

### Dec-4. 블로그 검색결과는 어디에도 저장하지 않음
- 영향도: significant · 출처: ai-suggested
- 문제 — 약관 2.3은 저장을 금지하고 2.4는 서버 이력 보관을 21일까지만 허용한다. 실행 기록 `runs/`에 무엇을 남길지 정해야 한다.
- 옵션
  - (A) 실행 기록에는 검색어와 보여 준 글 수만 남긴다
  - (B) 제목과 링크까지 남기고 21일 뒤 지운다
- 선택 — A
- 근거 — 비서에게 가는 도구 결과가 "글 N개를 보여 줬음"뿐이라 실행 기록에도 그것만 남는다. 삭제 기능이 필요 없다.
- 연관 설계 — Dec-1 · `Recorder.fetch_json()`, `.gitignore` · plan.md Phase 1, Phase 3

### Dec-5. `.env` 키 이름은 그대로 두고 NAVER API HUB 값을 넣음
- 영향도: local · 출처: ai-selected
- 문제 — 개발자센터는 2026-07-31부터 검색 API 신규 신청을 막았다. 새 키는 NAVER API HUB에서 받고 주소와 헤더가 다르다.
- 옵션
  - (A) `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` 이름을 그대로 쓴다
  - (B) `NCP_API_KEY_ID` 같은 새 이름으로 바꾼다
- 선택 — A
- 근거 — API HUB도 두 값을 Client ID와 Client Secret이라고 부른다. 이름을 바꾸면 설정과 문서만 바뀐다.
- 연관 설계 — `airang/tools/blog.py`, `.env.example` · plan.md Phase 1

### Dec-6. 비서가 블로그 링크를 쓰는 칸을 없앰 [SUPERSEDED by Dec-12]
- 영향도: local · 출처: ai-selected
- 문제 — `Evidence.blog_link`와 `propose_candidate`의 `source`는 비서가 블로그 링크를 적는 칸이다. Dec-1 뒤로 비서는 링크를 볼 수 없다.
- 옵션
  - (A) `Evidence.blog_link`를 지우고, 후보 출처는 코드가 "부모"로 저장한다
  - (B) 칸은 두고 프롬프트로 비우게 한다
- 선택 — A
- 근거 — 비서가 그 칸에 링크를 쓰면 지어낸 링크다. 후보는 부모가 후기를 보고 말한 장소다.
- 연관 설계 — Dec-1 · `airang/assistant/judgement.py`, `Assistant._candidate_approval()` · plan.md Phase 2

### Dec-7. 블로그 결과는 네이버가 준 순서와 내용 그대로, 태그만 지워 보여 줌
- 영향도: local · 출처: ai-selected
- 문제 — 약관 2.2는 가공 없이, 순위를 바꾸지 않고, 출처와 원문 링크를 붙여 보여 주라고 한다.
- 옵션
  - (A) 글마다 제목, 요약, 작성일, 링크를 네이버 순서대로 보여 주고 맨 위에 "네이버 블로그 검색결과"를 붙인다. 검색어 강조 태그 `<b>`와 HTML 엔티티만 되돌린다
  - (B) 제목과 링크만 보여 준다
- 선택 — A
- 근거 — 네이버가 준 항목을 빼지 않는 쪽이 "가공 없이"에 가깝다. 태그 제거는 화면에 글자로 보이지 않게 하는 처리다.
- 연관 설계 — Dec-1 · `blog_lines()` · plan.md Phase 1, Phase 3

### Dec-8. 부모에게 보일 블로그 결과는 `StepResult.blog_results`로 돌려줌
- 영향도: significant · 출처: ai-selected
- 문제 — 지금 `chat`과 `cli`는 판단 메시지와 질문만 출력한다. 도구 결과를 부모에게 보낼 통로가 없다.
- 옵션
  - (A) 실행마다 `ToolLog`를 만들어 도구가 결과를 쌓고, 실행이 끝나면 `StepResult.blog_results`로 돌려준다. 화면은 이것을 출력한다
  - (B) 도구가 출력 함수를 받아 바로 출력한다
- 선택 — A
- 근거 — 텔레그램(T7)도 같은 `StepResult`를 메시지로 바꾸면 된다. `Assistant`가 화면을 몰라도 된다(T6 Dec-13).
- 연관 설계 — T6 Dec-13 · `Assistant._send()`, `Assistant.answer()`, `ChatSession._step()`, `cli._print_step()` · plan.md Phase 2, Phase 3

### Dec-9. 정기 탐색의 후보 질문은 코드가 막음
- 영향도: local · 출처: ai-selected
- 문제 — Dec-2를 프롬프트로만 정하면 모델이 후보 질문을 할 수 있다.
- 옵션
  - (A) 정기 탐색 실행에서는 `propose_candidate`를 "코드 검사로 묻지 않음: 정기 탐색에서는 후보를 묻지 않음"으로 돌려보낸다
  - (B) 프롬프트로만 정한다
- 선택 — A
- 근거 — 묻기 전에 코드가 검사하는 기존 방식(T6)을 따른다.
- 연관 설계 — Dec-2 · `Assistant._check_question()` · plan.md Phase 2

### Dec-10. `propose_candidate`의 source 인자는 남기고 값은 무시함
- 영향도: local · 출처: ai-selected
- 문제 — Dec-6으로 후보 출처가 항상 "부모"가 되면서 도구의 source 인자가 필요 없어졌다.
- 옵션
  - (A) 인자는 남기고 `_candidate_approval`이 값을 무시한 채 "부모"로 저장한다
  - (B) 도구 서명에서 source를 뺀다
- 선택 — A
- 근거 — 도구 서명을 바꾸지 않아 기존 녹화와 테스트가 그대로 동작한다.
- 연관 설계 — Dec-6 · `Assistant._candidate_approval()` · plan.md Phase 2 · TDD 태스크 6

### Dec-11. 블로그 검색이 없으면 화면에 빈 줄을 넣지 않음
- 영향도: local · 출처: ai-selected
- 문제 — 블로그 줄과 판단 메시지 사이의 빈 줄을 블로그 결과가 없을 때도 넣을지 정해야 한다.
- 옵션
  - (A) 블로그 결과가 있을 때만 빈 줄을 넣는다
  - (B) 항상 빈 줄을 넣는다
- 선택 — A
- 근거 — 블로그 검색이 없는 대화의 출력이 지금과 같게 유지된다.
- 연관 설계 — Dec-8 · `ChatSession._step()` · `cli._print_step()` · plan.md Phase 3 · TDD 태스크 7

### Dec-12. 후보 출처는 코드가 부모 메시지로 "부모"와 "비서"로 나눔
- 영향도: local · 출처: user-suggested
- 문제 — Dec-6은 "후보는 부모가 후기를 보고 말한 장소"라고 보고 출처를 항상 "부모"로 저장했다. QA에서 비서가 "수원에 갈만한 곳 찾아줘"에 수원화성처럼 자기 지식으로 고른 장소를 후보로 물었고, 이것도 "부모"로 저장됐다. 실행 기록이 출처를 틀리게 남긴다.
- 옵션
  - (A) 비서가 고른 장소는 후보로 묻지 못하게 막는다
  - (B) 비서가 먼저 제안하는 것은 두고, 장소 이름이 이 대화의 부모 메시지에 있으면 "부모", 없으면 "비서"로 저장한다. 질문 카드 제목에 "부모 요청"·"비서 제안"을 보인다
- 선택 — B
- 근거 — 부모가 묻기 전에 먼저 제안하는 것이 아이랑의 목적이고, Dec-1 뒤로 비서가 먼저 장소를 떠올리는 길은 자기 지식뿐이다. 출처는 모델이 적은 값 대신 코드가 부모 메시지로 정해 지어낼 수 없다. `Evidence.blog_link`를 지운 것과 source 인자를 무시하는 것(Dec-10)은 그대로다.
- 연관 설계 — Dec-6(대체), Dec-10(유지) · `Assistant._candidate_approval()`, `_proposer()`, `Question.source`, `question_card()`
- 변경 히스토리 — Dec-6 대체, 사용자 승인
