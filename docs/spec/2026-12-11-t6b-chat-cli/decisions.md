# Decisions

### Dec-1. `chat` 한 번은 실행 ID 하나를 써서 앞 대화를 기억함
- 영향도: foundation · 출처: user-suggested
- 문제 — "거기 사람 많아?"처럼 앞 대화를 가리키는 말을 알아들을지 정해야 한다.
- 옵션
  - (A) 메시지마다 새 실행 ID를 쓴다. DB에 저장된 것만 안다
  - (B) `chat`을 연 동안 실행 ID 하나를 쓴다. 앞 대화를 기억한다
- 선택 — B
- 근거 — 대화형으로 쓰려면 앞 대화를 기억해야 한다.
- 연관 설계 — Dec-2(따름) · `Assistant.say`, `ChatSession` · plan.md Phase 1, Phase 2

### Dec-2. 대화에 답 안 한 질문이 있으면 그 질문에 먼저 답해야 다음 메시지를 받음
- 영향도: significant · 출처: ai-suggested
- 문제 — 답을 기다리는 질문이 있는 실행 ID에 새 메시지를 넣으면 Deep Agents가 그 질문의 멈춘 호출을 취소한다. 직접 확인했다. 취소된 질문에 나중에 답해도 도구가 실행되지 않는다.
- 옵션
  - (A) 그 대화의 질문에 먼저 답해야 다음 메시지를 받는다
  - (B) 새 메시지를 보내면 남은 질문을 취소하고 취소됐다고 보여 준다
- 선택 — A
- 근거 — 대회 규칙의 "외부 행동 전 사용자 승인"과 "최종 행동을 따라갈 수 있는 기록"에 맞게, 모든 승인 요청이 부모의 답으로 끝나게 한다.
- 연관 설계 — Dec-1 · T6 Dec-2 · `Assistant.say`, `QuestionsPendingError` · plan.md Phase 1

### Dec-3. 시각은 현재 시각으로 시작하고 `/now`로 옮김
- 영향도: local · 출처: ai-suggested
- 문제 — 토요일 아침 추천과 출발 알림을 기다리지 않고 확인할 방법이 필요하다.
- 옵션
  - (A) 현재 시각으로 시작한다. `/now 2026-12-19 08:00` 뒤로는 그 시각을 쓴다
  - (B) 현재 시각만 쓴다
- 선택 — A
- 근거 — 수동 확인과 시연 영상에서 원하는 시각의 장면을 바로 만들 수 있다.
- 연관 설계 — `ChatSession` · plan.md Phase 2

### Dec-4. 출발 알림은 `/tick`을 입력할 때만 보여 줌
- 영향도: local · 출처: ai-suggested
- 문제 — 출발 알림을 언제 보여 줄지 정해야 한다.
- 옵션
  - (A) 입력을 하나 처리할 때마다 확인해 바로 보여 준다
  - (B) `/tick`을 입력할 때만 보여 준다
- 선택 — B
- 근거 — 사용자 선택.
- 연관 설계 — `ChatSession` · plan.md Phase 2

### Dec-5. 화면은 입력창, 도구 진행 표시, 화살표 선택으로 만듦
- 영향도: significant · 출처: ai-suggested
- 문제 — Claude Code처럼 대화하는 화면을 어떻게 만들지 정해야 한다.
- 옵션
  - (A) `prompt_toolkit`의 입력창과 `choice()` 화살표 선택, 도구를 부를 때마다 한 줄 진행 표시
  - (B) `input()` 반복문과 `1=추가` 입력
- 선택 — A
- 근거 — 사용자 선택. 진행 표시는 시연 영상에서 판단 과정을 보여 준다. 심사 기준에 화면 꾸밈 가점은 없으므로 일정이 밀리면 입력창과 화살표 선택부터 줄인다.
- 연관 설계 — Dec-8 · Dec-9 · `airang/chat.py` · plan.md Phase 2, Phase 3

### Dec-6. `chat`을 열 때마다 새 대화로 시작함
- 영향도: local · 출처: ai-suggested
- 문제 — `chat`을 다시 열면 마지막 대화를 이어 갈지 정해야 한다.
- 옵션
  - (A) 매번 새 실행 ID로 시작한다. 프로필·기억·후보는 DB에 남는다
  - (B) 마지막 대화의 실행 ID로 이어서 연다
- 선택 — A
- 근거 — 단순하고, 대화가 길어질수록 커지는 모델 비용을 막는다. 앞 대화의 질문은 `/questions`로 답할 수 있다.
- 연관 설계 — Dec-1 · `Assistant.new_thread_id(now, "chat")` · plan.md Phase 3

### Dec-7. 대화의 메시지 하나는 단계 `turn-{n}`으로 기록함
- 영향도: local · 출처: ai-selected
- 문제 — `Assistant.start()`는 단계 이름을 `start`로 고정하고 앞 메시지를 0부터 센다. 같은 실행 ID에 두 번째 메시지를 넣으면 기록 파일과 모델 응답 기록 폴더를 덮어쓴다.
- 옵션
  - (A) 새 메서드 `Assistant.say()`가 단계 이름을 `turn-{그 대화의 부모 메시지 수 + 1}`로 정하고, 이번 메시지 앞의 기록은 결과에서 뺀다
  - (B) `start()`에 단계 이름 인자를 더한다
- 선택 — A
- 근거 — 기존 `start()`를 쓰는 `message`·`run` 명령과 테스트를 바꾸지 않는다. 번호가 입력 순서로 정해져 재생 때도 같다.
- 연관 설계 — T6 Dec-10 · T6 Dec-12 · `Assistant.say` · plan.md Phase 1

### Dec-8. 도구 진행 표시는 LangChain 콜백으로 받음
- 영향도: local · 출처: ai-selected
- 문제 — 비서가 도구를 부르는 순간을 화면에 알릴 방법이 필요하다.
- 옵션
  - (A) `Assistant(..., callbacks=...)`로 받은 콜백을 실행 설정 `config["callbacks"]`에 넣는다. `chat`은 `on_tool_start`에서 한 줄을 출력한다
  - (B) `agent.invoke` 대신 `agent.stream`으로 바꿔 갱신마다 읽는다
- 선택 — A
- 근거 — `_settle`의 멈춤·재개 흐름을 바꾸지 않는다.
- 연관 설계 — Dec-5 · `Assistant`, `ToolProgress` · plan.md Phase 1, Phase 2

### Dec-9. 대화 규칙은 `ChatSession`에 두고 화면 연결은 `run_chat()`에만 둠
- 영향도: local · 출처: ai-selected
- 문제 — 화면 라이브러리를 쓰는 코드를 테스트할 방법이 필요하다.
- 옵션
  - (A) `airang/chat.py`의 `ChatSession`이 입력 한 줄을 처리한다. 출력 함수 `show`와 질문 선택 함수 `ask`를 주입받는다. `run_chat()`만 `prompt_toolkit`을 쓴다
  - (B) `prompt_toolkit` 호출을 한 함수에 모두 둔다
- 선택 — A
- 근거 — 테스트는 가짜 `show`와 `ask`로 대화 흐름을 확인한다. 업무 규칙은 그대로 `Assistant`에 있다(T6 Dec-13).
- 연관 설계 — T6 Dec-13 · `airang/chat.py`, `airang/cli.py` · plan.md Phase 2, Phase 3

### Dec-10. 예약 실행과 앞 대화의 질문은 [나중에]를 고를 수 있음
- 영향도: local · 출처: ai-selected
- 문제 — `/run`과 `/questions`로 뜬 질문은 지금 대화와 다른 실행 ID에 있다.
- 옵션
  - (A) 그 질문의 선택지에 [나중에]를 더한다. 지금 대화의 질문에는 [나중에]가 없다
  - (B) 모든 질문에 바로 답하게 한다
- 선택 — A
- 근거 — 다른 실행 ID의 질문은 남겨 둬도 대화가 그 질문을 취소하지 않는다. 답한 곳만 실행하는 T6 Dec-2를 그대로 따른다.
- 연관 설계 — Dec-2 · T6 Dec-2 · `ChatSession` · plan.md Phase 2

### Dec-11. 저장된 대화 메시지는 모델 없는 읽기용 그래프로 읽음
- 영향도: local · 출처: ai-selected
- 문제 — langgraph 1.3은 `messages`를 나눠 저장해서, 체크포인트의 `channel_values`에 메시지가 없다. 계획 스니핏의 `_history()`로는 앞 대화가 빈 목록으로 읽힌다(TDD 태스크 1에서 직접 확인).
- 옵션
  - (A) `AgentState` 위에 아무것도 하지 않는 노드 하나를 둔 그래프를 같은 체크포인터로 `Assistant.__init__`에서 컴파일하고, `get_state()`로 읽는다
  - (B) 체크포인터의 `get_delta_channel_history()`로 쓰기 기록을 모아 메시지를 다시 만든다
  - (C) 비서 그래프를 만들어 `get_state()`로 읽는다
- 선택 — A
- 근거 — 공개 API인 `get_state()`만 쓴다. (B)는 베타 API라 반환 형식이 바뀔 수 있다. (C)는 그래프를 만들려면 `model_for`를 한 번 더 불러야 해서 단계 이름이 어긋난다.
- 연관 설계 — Dec-7 · `Assistant._history()`, `Assistant._send()` · plan.md Phase 1 스니핏
