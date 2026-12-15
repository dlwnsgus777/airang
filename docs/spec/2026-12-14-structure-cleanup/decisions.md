# Decisions

### Dec-1. 목록 규칙을 화면과 상관없는 `airang/assistant/questions.py`로 뺌
- 영향도: foundation · 출처: ai-suggested
- 문제 — "같은 종류 질문이 둘 이상이면 목록, 고르지 않은 곳은 [이번엔 패스]" 규칙이 `ChatSession._answer_all()` 안에 화면 콜백과 섞여 있다. 텔레그램 버튼은 답이 나중에 따로 와서 멈춰 기다리는 `ask`·`pick` 방식을 쓸 수 없다.
- 옵션
  - (A) 파일만 나눈다
  - (B) `Question`과 목록 규칙(`QuestionList`, `group_questions()`)을 화면과 상관없는 모듈로 옮긴다
- 선택 — B
- 근거 — 텔레그램은 `QuestionList`를 버튼으로 보이고, 답이 오면 `QuestionList.answers()`로 같은 규칙을 쓴다.
- 연관 설계 — `airang/assistant/questions.py` · `ChatSession._answer_all()` · plan.md Phase 2

### Dec-2. 지금 패키지를 그대로 두고 큰 파일만 나눔
- 영향도: significant · 출처: ai-suggested
- 문제 — 계층 패키지로 옮기면 정리는 깔끔하지만 거의 모든 import가 바뀐다. 마감까지 6일이고 텔레그램이 남았다.
- 옵션
  - (A) `airang/`, `airang/assistant/`, `airang/tools/`를 그대로 두고 큰 파일만 나눈다
  - (B) `domain / application / infra / interface` 패키지로 옮긴다
- 선택 — A
- 근거 — 바뀌는 범위가 작고, 테스트 532개로 동작이 그대로인지 확인할 수 있다.
- 연관 설계 — plan.md Phase 1~4

### Dec-3. 잘못된 동작 4개를 같은 브랜치에서 구조 정리 뒤 `fix` 커밋으로 고침
- 영향도: significant · 출처: ai-suggested
- 문제 — 코드 탐색에서 지금도 결과가 틀리는 곳 4개를 찾았다. 없는 질문의 `KeyError`, chat `/questions`·`/run`에서 기한 지난 질문, 출발 시각 형식 오류, 출발 알림 중복 등록이다.
- 옵션
  - (A) 같은 브랜치에서 구조 정리 커밋 뒤에 따로 고친다
  - (B) Backlog로 넘긴다
- 선택 — A
- 근거 — 앞의 둘은 텔레그램 버튼에서 바로 드러난다. 구조와 동작은 커밋을 나눠 섞지 않는다.
- 연관 설계 — Dec-12~15 · plan.md Phase 6

### Dec-4. ruff는 lint와 import 정렬만 적용함
- 영향도: local · 출처: ai-suggested
- 문제 — 개발 도구가 `pytest`뿐이라 import 모양과 기본 규칙 위반을 잡을 수단이 없다.
- 옵션
  - (A) lint 기본 규칙과 import 정렬(`I`)만 적용한다
  - (B) A에 더해 `ruff format`으로 전체 모양을 맞춘다
- 선택 — A. `line-length`는 120으로 둔다
- 근거 — B는 거의 모든 파일이 바뀌어 리뷰가 어렵다. 지금 코드의 한 줄 길이가 대부분 120 안이다.
- 연관 설계 — `pyproject.toml` · plan.md Phase 5

### Dec-5. 여러 사용자 지원과 서버 배포는 이 작업에서 다루지 않음
- 영향도: local · 출처: user-suggested
- 문제 — 여러 사용자를 전제로 할지, 심사 기간에 서버를 켜 둘지 논의했다.
- 옵션
  - (A) 이 작업과 Backlog에서 뺀다
  - (B) 이번에 함께 한다
- 선택 — A
- 근거 — 대회는 제출본 평가와 저장소 재현 검증이라 배포가 필요 없다. 심사에서는 한 사람씩 쓴다.
- 연관 설계 — 없음

### Dec-6. 기본 일정 상수를 `domain.py`로 옮기고 `config.py`에서 지움
- 영향도: local · 출처: ai-selected
- 문제 — `domain.py`가 `config.py`의 상수 4개를 가져오느라 도메인을 불러올 때 pydantic과 dotenv까지 불러온다.
- 옵션
  - (A) 상수를 `domain.py`로 옮긴다
  - (B) 그대로 둔다
- 선택 — A
- 근거 — 상수를 쓰는 곳은 `Schedule`의 기본값뿐이다. 도메인은 설정에 기대지 않는다.
- 연관 설계 — `Schedule` · plan.md Phase 1

### Dec-7. `parse_arrival`과 `TIME_FORMAT_ERROR`를 `domain.py`로 옮김
- 영향도: local · 출처: ai-selected
- 문제 — 서울 시각 문자열을 읽는 `parse_arrival`이 `tools.py`에 있어 chat, cli, scenario, runner, agent가 모두 도구 모듈을 import한다.
- 옵션
  - (A) `domain.py`의 `KST` 옆으로 옮긴다
  - (B) 그대로 둔다
- 선택 — A. 이름은 그대로 둔다
- 근거 — 시각 규칙은 도메인이 `require_kst`로 이미 다룬다. 이름을 바꾸면 고칠 곳만 늘어난다.
- 연관 설계 — plan.md Phase 1

### Dec-8. `build_app`을 `airang/app.py`로 옮겨 chat과 cli의 서로 import를 없앰
- 영향도: local · 출처: ai-selected
- 문제 — `run_chat`이 함수 안에서 `airang.cli.build_app`을 가져오고, `cli.py`는 `airang.chat`을 가져온다.
- 옵션
  - (A) `build_app`을 새 모듈로 옮긴다
  - (B) 그대로 둔다
- 선택 — A. `scenario_app`은 cli 전용이라 `cli.py`에 둔다
- 근거 — 텔레그램 봇도 같은 `build_app`을 쓴다. `tests/test_cli.py`가 `cli.build_app`을 바꿔 끼우므로 `cli.py`는 같은 이름으로 import한다.
- 연관 설계 — plan.md Phase 1

### Dec-9. 승인 질문 검사와 질문 문장 만들기를 `airang/assistant/approvals.py`의 `ApprovalChecker`로 옮김
- 영향도: significant · 출처: ai-selected
- 문제 — `runner.py`에 대화 진행, 승인 질문 검사 4개, 출발 알림 질문 문장 만들기가 섞여 있다.
- 옵션
  - (A) 검사와 `departure_lines()`를 `ApprovalChecker`로 옮기고 `Assistant`가 그것을 쓴다
  - (B) 검사를 함수 모음으로 옮긴다
- 선택 — A. `agent._context`는 `review_context`로 이름을 바꿔 공개한다
- 근거 — 검사 넷이 `deps`를 같이 쓴다. `departure_lines()`는 화면이 아니라 저장되는 질문 문장이라 검사 옆에 둔다.
- 연관 설계 — `Assistant._settle()` · `Assistant.open_questions()` · plan.md Phase 3

### Dec-10. 도구 정의를 세 모듈로 나누되 `build_tools()`가 지금 순서대로 합침
- 영향도: significant · 출처: ai-selected
- 문제 — 도구 16개가 `build_tools()` 하나 안에 있다. 도구 순서와 설명 문장은 모델 입력이라 하나라도 바뀌면 저장한 재생 응답 13개가 모두 깨진다.
- 옵션
  - (A) 읽기·승인·기록 도구 모듈로 나누고 `build_tools()`가 이름 순서표대로 합친다
  - (B) 그대로 둔다
- 선택 — A
- 근거 — 파일은 책임별로 나뉘고 모델 입력은 그대로다. 재생 장면 테스트가 이것을 확인한다.
- 연관 설계 — `airang/assistant/read_tools.py` · `approval_tools.py` · `record_tools.py` · plan.md Phase 4

### Dec-11. chat 화면 함수는 `airang/chat_screen.py`로, 대화 흐름은 `airang/chat.py`에 둠
- 영향도: local · 출처: ai-selected
- 문제 — `chat.py`에 `ChatSession`과 prompt_toolkit 화면 함수가 함께 있다.
- 옵션
  - (A) 화면 함수와 `run_chat()`을 `chat_screen.py`로 옮긴다
  - (B) `airang/chat/` 패키지를 만든다
- 선택 — A
- 근거 — Dec-2를 따른다. `ChatSession`은 화면 모듈을 import하지 않는다.
- 연관 설계 — Dec-2 (따름) · plan.md Phase 2

### Dec-12. 없는 질문에 답하면 `QuestionNotFoundError`를 냄
- 영향도: local · 출처: ai-selected
- 문제 — `Assistant.answer()`가 파이썬 `KeyError`를 내서 chat에 따옴표 붙은 문장이 보이고 오류 로그가 남는다.
- 옵션
  - (A) `DomainError`를 잇는 `QuestionNotFoundError`를 낸다
  - (B) 그대로 둔다
- 선택 — A. 문장은 `없는 질문입니다: N`으로 같다
- 근거 — chat과 cli는 `DomainError`를 이미 문장으로 보인다.
- 연관 설계 — Dec-3 · plan.md Phase 6

### Dec-13. chat에서 답이 도메인 규칙에 걸리면 그 문장을 보이고 남은 질문을 이어서 묻음
- 영향도: local · 출처: ai-selected
- 문제 — `/questions`·`/run` 경로에서 기한 지난 질문에 답하면 "처리하지 못했습니다"로 끝나고 목록의 남은 질문에 답하지 않는다.
- 옵션
  - (A) 질문 하나의 답에서 난 `DomainError`를 잡아 문장을 보이고 다음 질문으로 간다
  - (B) `handle()`에서 `DomainError`만 문장으로 보인다
- 선택 — A
- 근거 — 남은 질문은 기한이 남아 있을 수 있다. 대화 경로의 기존 안내와 같은 문장을 보인다.
- 연관 설계 — Dec-3 · `ChatSession._answer_all()` · plan.md Phase 6

### Dec-14. 출발 시각 형식이 틀리면 그 질문만 묻지 않음
- 영향도: local · 출처: ai-selected
- 문제 — `_departure_approval`이 시각 형식 오류를 잡지 않아 턴 전체가 실패한다.
- 옵션
  - (A) 일정 알림처럼 `날짜·시각 형식 오류`로 막고 비서에게 알린다
  - (B) 그대로 둔다
- 선택 — A
- 근거 — 일정 알림 검사와 같은 규칙이다.
- 연관 설계 — Dec-3 · Dec-9 · plan.md Phase 6

### Dec-15. 같은 장소·같은 출발 시각의 예약 알림이 있으면 출발 알림을 다시 저장하지 않음
- 영향도: local · 출처: ai-selected
- 문제 — `schedule_departure`는 같은 승인으로 두 번 실행되면 알림을 두 번 저장한다. `schedule_alert`에는 이 검사가 있다.
- 옵션
  - (A) 예약된 알림 중 장소 키와 출발 시각이 승인과 같은 것이 있으면 `이미 등록했습니다`를 돌려준다
  - (B) `reminders` 테이블에 `approval_id` 칸을 더한다
- 선택 — A
- 근거 — 테이블을 바꾸지 않는다. `Assistant._reminder_saved()`가 이미 같은 기준으로 등록 여부를 본다.
- 연관 설계 — Dec-3 · plan.md Phase 6

### Dec-16. 한 번에 멈춘 질문은 비서가 도구를 부른 순서대로 번호를 매김
- 영향도: local · 출처: ai-selected
- 문제 — 비서가 승인 도구를 한 번에 여러 개 부르면 멈춤(`__interrupt__`) 순서가 실행마다 바뀐다. 30번 실행에서 세 질문의 순서가 5가지로 나왔다. 질문 번호가 바뀌면 녹화 재생의 단계 이름(`answer-{번호}`)이 어긋나 `choice` 재생 장면이 가끔 실패한다.
- 옵션
  - (A) `Assistant._settle()`에서 멈춤을 마지막 AI 메시지의 도구 호출 순서로 정렬한다
  - (B) 테스트에서만 순서를 무시한다
- 선택 — A
- 근거 — 심사 재현에서도 같은 녹화가 같은 결과를 내야 한다. 멈춤 값의 `tool_call_id`로 순서를 알 수 있다.
- 연관 설계 — Dec-3(구조 정리 전 별도 `fix` 커밋) · plan.md Phase 3(`ApprovalChecker`로 옮길 때 정렬은 `_settle`에 남김)
