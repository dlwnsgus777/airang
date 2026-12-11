# Decisions

### Dec-1. 승인은 비서가 도구를 부른 자리에서 멈추고 버튼 입력으로 이어 감
- 영향도: foundation · 출처: ai-suggested
- 문제 — 후보 추가와 출발 알림 등록은 부모가 승인한 뒤에만 실행해야 한다. 멈추는 방식을 정해야 한다.
- 옵션
  - (A) LangGraph 승인 멈춤(interrupt)과 SQLite 체크포인터로 도구 호출 자리에서 멈추고, 버튼 입력으로 그 자리부터 이어 간다
  - (B) 도구는 승인 요청만 저장하고 실행을 끝낸다. 버튼은 비서 없이 코드가 바로 실행한다
- 선택 — A
- 근거 — spec의 "껐다 켜도 멈춘 지점부터 이어진다"를 그대로 따른다. 대회의 "외부 행동 전 승인"을 Deep Agents 기능으로 보여 준다. 만료 검사는 기존 `ApprovalRequest`가 맡는다.
- 연관 설계 — Dec-2, Dec-3, Dec-8, Dec-9 · `airang/assistant/runner.py` · plan.md Phase 4

### Dec-2. 여러 곳은 한 번에 묻고, 답한 곳만 바로 실행하며, 답 없는 곳은 만료 뒤 다시 물을 수 있음
- 영향도: significant · 출처: user-suggested
- 문제 — 한 번의 탐색에서 후보가 여러 곳 나오면 묻는 방식과 일부만 답했을 때의 처리를 정해야 한다.
- 옵션
  - (A1) 한 곳씩 묻는다
  - (A2) 한 번에 묻고 모두 답해야 이어 간다
  - (사용자안) 한 번에 묻고, 답한 곳은 바로 실행한다. 답 없는 곳은 다음 탐색에서 다시 물을 수 있다
- 선택 — 사용자안
- 근거 — 부모가 누른 [추가]가 버려지지 않는다. 직접 확인한 결과, 멈춘 도구 호출이 장소마다 따로 생기고 하나만 재개하면 그 도구만 실행된다.
- 연관 설계 — Dec-3 · plan.md 4-8

### Dec-3. 승인 멈춤은 `HumanInTheLoopMiddleware(interrupt_mode="per_call")`를 직접 넣어 만듦
- 영향도: significant · 출처: ai-selected
- 문제 — `create_deep_agent(interrupt_on=...)`은 모델 한 턴의 도구 호출을 한 번에 묶어 멈춘다. 묶이면 모든 답이 와야 이어 간다.
- 옵션
  - (A) `interrupt_on`을 쓰지 않고 `middleware`에 `HumanInTheLoopMiddleware({...}, interrupt_mode="per_call")`를 넣는다
  - (B) 도구 안에서 `interrupt()`를 직접 부른다
- 선택 — A
- 근거 — 도구 호출마다 따로 멈추고, `Command(resume={interrupt_id: 결정})`로 하나씩 재개된다. 도구 본문은 승인 뒤에만 돈다.
- 연관 설계 — Dec-2 · `build_agent()` · plan.md Phase 4 스니핏

### Dec-4. 버튼 짝과 거절 기록
- 영향도: significant · 출처: ai-suggested
- 문제 — 버튼 네 종류가 어떤 질문에 붙는지와 거절의 효과를 정해야 한다.
- 옵션
  - (A) 후보 질문은 [추가][이번엔 패스][다시 보지 않기], 추천은 [등록][이번엔 패스][다시 보지 않기]. 거절하면 "{장소}은 {버튼}" 문장을 기억에 남긴다
  - (B) 거절 버튼을 하나로 둔다
- 선택 — A
- 근거 — spec의 거절 두 종류를 두 질문에 똑같이 쓴다. 설계 문서의 "거절은 기억에 자동으로 남는다"를 따른다.
- 연관 설계 — `Answer` · `Assistant.answer()` · plan.md 4-1, 4-11

### Dec-5. T6에서 만드는 쓰기 도구는 다섯 개
- 영향도: significant · 출처: ai-suggested
- 문제 — T6에서 만들 쓰기 도구의 범위를 정해야 한다.
- 옵션
  - (A) 후보 추가(승인), 출발 알림 등록(승인), 기억 저장, 주말 일정 있음 저장, 다녀옴 기록. 대화로 프로필 수정은 T7, 휴관 제외와 정정 알림은 T8, 예약 시각 변경은 T9
  - (B) 모든 쓰기 도구를 T6에서 만든다
- 선택 — A
- 근거 — T6만 끝나도 대회 조건을 채운다. 나머지는 텔레그램 작업과 함께 확인한다.
- 연관 설계 — `build_tools()` · plan.md Phase 3

### Dec-6. 다녀온 곳은 30일 동안 추천·질문하지 않음
- 영향도: significant · 출처: user-suggested
- 문제 — 다녀온 곳을 바로 다시 추천하면 같은 말을 반복한다. 한 달 뒤에는 다시 추천해야 한다.
- 옵션
  - (a) 부모가 다녀왔다고 말했을 때만 다녀온 것으로 본다
  - (b) (a)에 더해 그 장소의 출발 알림을 보냈을 때도 다녀온 것으로 본다
- 선택 — (b). 다녀온 시각부터 30일 동안 빠진다. "다시 보지 않기" 장소는 30일이 지나도 돌아오지 않는다.
- 근거 — 부모가 따로 말하지 않아도 다음 주에 같은 곳을 다시 추천하지 않는다. 기존 패스 기한(`passed_until`)을 써서 DB 열을 늘리지 않는다. 더 긴 패스 기한이 있으면 그대로 둔다.
- 연관 설계 — `Candidate.mark_visited()` · `Assistant.due_reminders()` · spec 불변성 · plan.md 4-2, 4-6, 4-15

### Dec-7. 승인 질문을 보이기 전에 코드가 검사하고, 걸리면 묻지 않고 비서에게 이유를 돌려줌
- 영향도: significant · 출처: ai-selected
- 문제 — 멈출 때 부모에게 보이는 추천 문장은 아직 코드 검사를 거치지 않았다. 모델 판단은 검사 뒤에만 전달해야 한다.
- 옵션
  - (A) 멈춘 뒤 질문으로 저장하기 전에 검사한다. 추천은 `review_judgement()`로, 후보 질문은 다시 보지 않기·답 기다림·이미 후보·패스 기한으로 검사한다. 걸리면 그 호출을 거절로 바로 재개하고 이유를 도구 결과로 돌려준다
  - (B) 실행이 끝난 판단만 검사한다
- 선택 — A
- 근거 — T5의 검사 규칙을 그대로 다시 쓴다. 부모에게 검사하지 않은 문장이 가지 않는다.
- 연관 설계 — T5 Dec-3 · `Assistant._register_questions()` · plan.md 4-10

### Dec-8. 멈춘 지점은 별도 파일 `airang-checkpoints.db`에 `SqliteSaver`로 저장
- 영향도: local · 출처: ai-selected
- 문제 — 프로그램을 껐다 켜도 이어 가려면 멈춘 지점을 파일에 저장해야 한다.
- 옵션
  - (A) `langgraph-checkpoint-sqlite`의 `SqliteSaver`로 별도 파일에 저장한다
  - (B) 도메인 DB `airang.db`에 같이 저장한다
- 선택 — A
- 근거 — 도메인 테이블과 LangGraph 테이블이 섞이지 않는다. `.gitignore`의 `*.db`가 이미 막는다.
- 연관 설계 — `Settings.checkpoint_path` · pyproject.toml · plan.md 5

### Dec-9. 승인 요청과 멈춘 도구 호출의 연결은 새 테이블 `paused_calls`에 저장
- 영향도: local · 출처: ai-selected
- 문제 — 버튼은 승인 요청 번호로 오고, 재개에는 실행 ID와 멈춤 ID가 필요하다.
- 옵션
  - (A) 새 테이블 `paused_calls(approval_id, thread_id, interrupt_id, place_name, message)`
  - (B) `approvals` 테이블에 열을 더한다
- 선택 — A
- 근거 — `CREATE TABLE IF NOT EXISTS`는 기존 테이블에 열을 더하지 않는다. 새 테이블은 기존 DB 파일에서도 바로 생긴다. 승인 도구는 `Store.find_approved(종류, 장소 키)`로 승인된 요청을 찾아 도메인 메서드에 넘긴다.
- 연관 설계 — `PausedCall` · `Store.save_paused_call()` · plan.md 4-3, 4-4

### Dec-10. 모델 응답 기록 폴더는 실행 단계마다 나눔
- 영향도: local · 출처: ai-selected
- 문제 — 재개는 새 프로세스에서 모델을 새로 만든다. 순번이 1부터 다시 시작해 앞 단계의 기록을 덮어쓴다.
- 옵션
  - (A) `fixtures/llm/{실행 ID}/{단계}/`. 단계는 `start` 또는 `answer-{승인 요청 번호}`
  - (B) 폴더의 파일 수를 세서 순번을 이어 간다
- 선택 — A
- 근거 — 단계 이름이 입력으로 정해져 재생 때도 같은 폴더를 찾는다.
- 연관 설계 — T5 Dec-6 · `Assistant(model_for=...)` · plan.md 4-20

### Dec-11. 재개 뒤 검사에 쓸 혼잡도 결과는 대화 기록의 `check_crowd` 결과에서 다시 만듦
- 영향도: local · 출처: ai-selected
- 문제 — 실행 기록기 `ToolLog`는 프로세스 안에만 있다. 재개하면 멈추기 전에 받은 혼잡도가 사라져 근거가 지워진다.
- 옵션
  - (A) `ToolLog.from_messages(messages)`가 대화 기록의 `check_crowd` 도구 결과 JSON을 `CrowdResult`로 되돌린다
  - (B) 혼잡도 결과를 DB에 따로 저장한다
- 선택 — A
- 근거 — 체크포인터가 대화 기록을 이미 저장한다. 저장 공간을 늘리지 않는다.
- 연관 설계 — T5 Dec-10 · plan.md 4-7

### Dec-12. 실행 기록은 단계마다 Markdown 파일 하나 `runs/{실행 ID}-{단계}.md`
- 영향도: local · 출처: ai-selected
- 문제 — 심사위원이 LangSmith 없이도 실행을 따라가야 한다.
- 옵션
  - (A) 단계마다 Markdown 파일. 입력, 도구 호출과 결과, 판단, 코드 검사, 질문과 답, 최종 행동, 토큰 수, 완료 여부
  - (B) JSON 파일
- 선택 — A
- 근거 — spec이 "사람이 읽는 파일"을 요구한다.
- 연관 설계 — `write_run()` · plan.md 4-17

### Dec-13. `cli.py`는 argparse 하위 명령이고, 업무 규칙은 `Assistant`에 둠
- 영향도: local · 출처: ai-selected
- 문제 — 터미널 입력 형태와 규칙 위치를 정해야 한다.
- 옵션
  - (A) `profile`, `schedule`, `message`, `run`, `answer`, `questions`, `tick` 하위 명령. `cli.py`는 읽고 출력만 한다
  - (B) 대화형 입력 화면
- 선택 — A
- 근거 — 시나리오 재생(T10)이 같은 명령을 순서대로 부를 수 있다. 텔레그램(T7)이 같은 `Assistant`를 쓴다.
- 연관 설계 — `airang/cli.py` · plan.md Phase 6

### Dec-14. `run_agent()`에서 비서 생성 부분을 `build_agent()`로 먼저 떼어 냄
- 영향도: local · 출처: ai-selected
- 문제 — T6은 체크포인터와 승인 미들웨어를 붙인 같은 비서가 필요하다. 지금은 `run_agent()` 안에서만 비서를 만든다.
- 옵션
  - (A) 동작을 바꾸지 않고 `build_agent(model, deps, now, log, *, checkpointer=None, approval=False)`로 떼어 낸 뒤 기능을 더한다
  - (B) `runner.py`에서 `create_deep_agent`를 따로 부른다
- 선택 — A
- 근거 — 비서 설정(프롬프트, 판단 형식, 호출 상한)이 한 곳에 있다. 구조 변경은 기능 커밋과 나눈다.
- 연관 설계 — plan.md Phase 1

### Dec-15. 추천을 보냈다는 기록은 추천 질문을 보일 때 남김
- 영향도: local · 출처: ai-selected
- 문제 — "같은 주말 같은 추천"은 보낸 추천 기록으로 막는다. 기록 시점을 정해야 한다.
- 옵션
  - (A) 출발 알림 등록 질문을 부모에게 보일 때 `record_recommendation()`
  - (B) 부모가 [등록]을 누를 때
- 선택 — A
- 근거 — spec은 "이미 보낸 추천"을 막는다. 거절한 추천도 보낸 것이다.
- 연관 설계 — plan.md 4-10

### Dec-16. [등록] 뒤 출발 알림이 저장되지 않으면 그 단계를 미완료로 기록
- 영향도: local · 출처: ai-selected
- 문제 — 판단이 요구한 행동을 다 했는지 검사해야 한다.
- 옵션
  - (A) [등록]으로 재개한 뒤, 승인 요청의 장소와 출발 시각이 같은 예약된 출발 알림이 없으면 미완료
  - (B) 판단 메시지를 읽어 검사한다
- 선택 — A
- 근거 — DB에 실제로 남은 것으로 판단한다.
- 연관 설계 — `StepResult.completed` · plan.md 4-14

### Dec-17. 실행 ID는 `{지금:%Y%m%d-%H%M}-{종류}`
- 영향도: local · 출처: ai-selected
- 문제 — 체크포인터와 기록 폴더가 쓸 실행 ID가 재생 때도 같아야 한다.
- 옵션
  - (A) 지금 시각과 종류(`message`, `search`, `recommend`). 이미 있으면 `-2`, `-3`을 붙인다
  - (B) 무작위 ID
- 선택 — A
- 근거 — 시나리오의 시각과 입력 순서가 같으면 같은 ID가 나온다.
- 연관 설계 — `Assistant.new_thread_id()` · plan.md Phase 4

### Dec-18. 이미 물은 interrupt는 만료 여부와 상관없이 다시 묻지 않음
- 영향도: local · 출처: ai-selected
- 문제 — 다른 질문에 답해 재개한 뒤 남은 interrupt 가운데 무엇을 새 질문으로 보일지 정해야 한다.
- 옵션
  - (A) `Store.get_paused_call_by_interrupt(interrupt_id)`로 `PausedCall`이 이미 있는 interrupt는 건너뛴다
  - (B) `list_open_questions(now)`로 만료 전 대기 질문만 걸러 낸다
- 선택 — A
- 근거 — B는 만료된 질문의 interrupt를 새 질문으로 다시 보여, 같은 장소를 한 단계 안에서 두 번 묻는다.
- 연관 설계 — Dec-2(만료 뒤 재질문은 다음 탐색에서) · Dec-9 · `Assistant._settle`, `Store` · plan.md Phase 4 `_settle`

### Dec-19. 출발 알림 질문의 만료 문장은 "이미 지난 시각입니다."
- 영향도: local · 출처: ai-selected
- 문제 — 출발 시각이 지난 뒤 [등록]을 누르면 부모에게 보일 문장을 정해야 한다.
- 옵션
  - (A) `runner`가 `ApprovalExpiredError`를 잡아 `EXPIRED_DEPARTURE` 문장으로 바꿔 올린다
  - (B) 도메인의 "지난 요청입니다."를 그대로 쓴다
- 선택 — A
- 근거 — 출발 알림은 시각이 지났다는 이유가 부모에게 더 분명하다. 후보 질문 만료는 도메인 문장을 그대로 쓴다.
- 연관 설계 — `Assistant.answer` · plan.md 4-12

### Dec-20. 후보가 없는 장소로 출발 알림을 보내면 후보를 만들어 다녀옴을 남김
- 영향도: local · 출처: ai-selected
- 문제 — 출발 알림 질문은 후보 행 없이도 만들어지므로, 알림을 보낼 때 다녀옴 30일을 어디에 남길지 정해야 한다.
- 옵션
  - (A) 승인된 출발 알림 요청의 `PausedCall.place_name`으로 후보를 만들고 `mark_visited`한다. 기록이 없으면 `place_key`를 이름으로 쓴다
  - (B) 후보가 없으면 다녀옴을 남기지 않는다
- 선택 — A
- 근거 — B는 30일 안에 같은 장소를 다시 묻게 되어 다녀옴 규칙을 어긴다.
- 연관 설계 — Dec-6(따름) · `Assistant.due_reminders` · plan.md 4-15

### Dec-21. 실행 기록 파일은 공개 메서드 끝에서 씀
- 영향도: local · 출처: ai-selected
- 문제 — `write_run`을 부를 위치를 정해야 한다.
- 옵션
  - (A) `start`, `answer`, `scheduled`의 끝에서 부른다
  - (B) `_settle` 안에서 부른다
- 선택 — A
- 근거 — `answer`가 `_settle` 뒤에 미완료 여부를 바꾸므로, 그 뒤에 써야 파일의 완료 줄이 맞다.
- 연관 설계 — Dec-12 · Dec-16 · `Assistant`, `runlog.write_run` · plan.md Phase 5

### Dec-22. `cli`는 `Assistant`의 공개 메서드만 부름
- 영향도: local · 출처: ai-selected
- 문제 — `profile`·`schedule` 명령이 저장소에 직접 쓸지 정해야 한다.
- 옵션
  - (A) `Assistant.save_profile`, `Assistant.save_schedule`을 더해 그것만 부른다
  - (B) `cli`가 `Store`에 직접 쓴다
- 선택 — A
- 근거 — Dec-13대로 입력기에는 규칙과 저장을 두지 않는다. 텔레그램 봇도 같은 메서드를 쓴다.
- 연관 설계 — Dec-13(따름) · `airang/cli.py`, `Assistant` · plan.md Phase 6

### Dec-23. 모든 cli 명령은 `--now "YYYY-MM-DD HH:MM"`을 받음
- 영향도: local · 출처: ai-selected
- 문제 — 재생과 수동 확인에서 시각을 고정할 방법을 정해야 한다.
- 옵션
  - (A) `message`, `answer`, `questions`, `tick`, `run`이 모두 `--now`를 받고, 없으면 현재 KST 시각을 쓴다
  - (B) 환경 변수 하나로 시각을 고정한다
- 선택 — A
- 근거 — 명령마다 시각이 달라야 만료·출발 시각 시나리오를 한 줄씩 재현할 수 있다.
- 연관 설계 — Dec-17(실행 ID에 쓰임) · `airang/cli.py` · plan.md 수동 확인
