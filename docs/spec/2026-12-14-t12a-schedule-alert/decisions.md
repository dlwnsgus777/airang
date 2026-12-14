# Decisions

### Dec-1. T12를 T12a(일정 알림)와 T12b(알림장)로 나눔
- 영향도: significant · 출처: user-suggested
- 문제 — spec의 T12는 크기 L이라 시작 전에 하위 작업으로 나눠야 한다.
- 옵션
  - (A) 계획 하나에 Phase 1 일정 알림, Phase 2 알림장을 둔다
  - (B) 계획을 T12a 일정 알림과 T12b 알림장 두 개로 나눈다
- 선택 — B
- 근거 — 사용자가 계획을 나누자고 정했다. T12b는 T12a의 일정 알림 도구를 그대로 쓴다.
- 연관 설계 — `docs/spec/spec-airang.md` 하위 작업 표 · plan.md 2. Scope

### Dec-2. 텔레그램(T7~T9)을 맨 마지막으로 미룸
- 영향도: significant · 출처: user-suggested
- 문제 — 마감까지 7일 남았고, spec 순서는 T12 다음에 텔레그램이다.
- 옵션
  - (A) spec 순서대로 T12 → T7~T9 → T10 → T11
  - (B) T12 → T10 → T11을 `chat` 기준으로 먼저 끝내고, 텔레그램은 시간이 남을 때 붙인다
- 선택 — B
- 근거 — 대회 필수 조건과 재현 검증은 `chat`과 재생 모드로 채워진다. 텔레그램을 기다리면 제출물이 마감 직전에 몰린다.
- 연관 설계 — `docs/spec/spec-airang.md` 하위 작업 표 의존 관계

### Dec-3. 일정 알림을 새 승인 종류와 새 테이블로 추가
- 영향도: foundation · 출처: ai-suggested
- 문제 — 출발 알림(`Reminder`)은 장소와 출발 시각을 전제로 한다. 보낸 뒤 장소를 다녀온 곳으로 기록하고, 거절하면 장소 거절로 기록하고, 반복 칸이 없다.
- 옵션
  - (A) `ApprovalKind.SCHEDULE_ALERT`와 `Alert`, `alerts` 테이블을 새로 만든다. 출발 알림 코드는 두고, 질문 만들기·거절 처리·`tick` 세 곳만 종류에 따라 가른다
  - (B) `Reminder`를 종류·내용·반복을 가진 일반 알림으로 먼저 바꾼 뒤 일정 알림을 얹는다
- 선택 — A
- 근거 — 마감이 가깝고 알림 종류가 더 늘 계획이 없다. 이미 동작하는 출발 알림과 그 테스트를 건드리지 않는다.
- 연관 설계 — `airang/domain.py`, `airang/store.py`, `Assistant._check_question()`, `Assistant.answer()` · plan.md Phase 1~3

### Dec-4. 기본 알림 시각은 보내는 날 전날 20:00
- 영향도: significant · 출처: ai-suggested
- 문제 — 부모는 "보내야 하는 날"을 말한다. 알림은 그 전에 나가야 한다.
- 옵션
  - (A) 전날 20:00. 지났으면 당일 07:30. 둘 다 지났으면 등록하지 않는다
  - (B) 당일 07:30
- 선택 — A
- 근거 — 저녁에 미리 챙길 시간이 있다. 부모가 알림 시각을 말하면 그 시각을 쓴다. 매주 알림은 전날 20:00이 지났으면 다음 주 전날 20:00부터 시작한다.
- 연관 설계 — `alert_time()` · plan.md Phase 1 · 4-1

### Dec-5. 알림 멈추기는 승인 없이 바로 실행
- 영향도: significant · 출처: ai-suggested
- 문제 — "이제 낮잠 이불 안 챙겨도 돼"에 반복 알림을 멈춰야 한다.
- 옵션
  - (A) `stop_alert` 도구가 승인 없이 바로 멈추고 멈춘 알림 이름을 답한다
  - (B) 멈추기도 승인을 받는다
- 선택 — A
- 근거 — 외부 행동 전 승인은 밖으로 보내거나 등록하는 행동이 대상이다. 멈추기는 보낼 메시지를 줄이고, 부모가 직접 요청했다.
- 연관 설계 — `stop_alert` · plan.md Phase 2 · 4-2

### Dec-6. 일정 알림 승인은 내용과 보내는 날짜로 찾고, 알림 시각은 승인에서 가져옴
- 영향도: significant · 출처: ai-selected
- 문제 — 지금 승인은 장소 키로 찾는다. 같은 "체육복"이 날짜만 다르면 예전 승인과 섞인다. 질문 때와 [등록] 때의 "지금"이 달라 기본 시각을 다시 계산하면 시각이 바뀔 수 있다.
- 옵션
  - (A) 승인 대상 키를 `alert_key(text, due_date)`(공백 뺀 내용 + 보내는 날짜)로 한다. 알림 시각은 질문 때 정한 승인의 `expires_at`을 쓴다
  - (B) 승인 번호를 도구 인자로 넘긴다
- 선택 — A
- 근거 — 출발 알림이 `expires_at`을 출발 시각으로 쓰는 방식(`Reminder.schedule`)과 같다. 도구 서명에 비서가 지어낼 수 있는 번호를 넣지 않는다.
- 연관 설계 — Dec-3 · `ApprovalRequest.for_alert()`, `Alert.schedule()`, `schedule_alert` · plan.md Phase 1~2

### Dec-7. 일정 알림 질문의 버튼은 [등록] [이번엔 패스]
- 영향도: local · 출처: ai-selected
- 문제 — [다시 보지 않기]는 장소를 영원히 빼는 버튼이다. 준비물 알림에는 뜻이 없다.
- 옵션
  - (A) `Answer.fits`에서 일정 알림에 [등록]과 [이번엔 패스]만 맞게 한다. 패스는 후보와 기억에 아무것도 남기지 않는다
  - (B) 버튼 네 개를 모두 둔다
- 선택 — A
- 근거 — 지금 거절 처리(`_apply_rejection`)는 장소 후보를 만든다. 일정 알림 거절이 장소로 기록되면 안 된다.
- 연관 설계 — Dec-3 · `Answer.fits()`, `Assistant.answer()` · plan.md Phase 1~2

### Dec-8. 일정 알림 질문은 알림 시각까지 유효
- 영향도: local · 출처: ai-selected
- 문제 — 답이 늦으면 알림 시각이 지날 수 있다.
- 옵션
  - (A) 승인 만료를 알림 시각으로 한다. 지난 뒤 [등록]은 실행하지 않고 "이미 지난 시각입니다."라고 알린다
  - (B) 다음 탐색 시각까지 유효하게 한다
- 선택 — A
- 근거 — 출발 알림과 같은 규칙이다. 알림 시각이 지난 승인은 쓸모가 없다.
- 연관 설계 — `ApprovalRequest.for_alert()`, `EXPIRED_DEPARTURE` · plan.md Phase 2

### Dec-9. 매주 알림은 보낸 뒤 지금보다 뒤인 가장 가까운 주로 넘어감
- 영향도: local · 출처: ai-selected
- 문제 — `tick`을 몇 주 동안 안 부르면 지난 회차가 쌓인다.
- 옵션
  - (A) 보낼 때 한 번만 보여 주고, 다음 알림 시각을 지금보다 뒤가 될 때까지 7일씩 미룬다
  - (B) 놓친 회차를 모두 보여 준다
- 선택 — A
- 근거 — 지난 주의 준비물 알림을 여러 번 보여 주면 부모에게 쓸모가 없다.
- 연관 설계 — `Alert.fire()` · plan.md Phase 1

### Dec-10. 승인된 일정 알림은 알림 끔 상태에서도 보냄
- 영향도: local · 출처: ai-selected
- 문제 — 알림 끔 상태에서 일정 알림을 보낼지 정해야 한다.
- 옵션
  - (A) 보낸다
  - (B) 보내지 않는다
- 선택 — A
- 근거 — spec은 부모가 직접 승인한 출발 알림을 알림 끔 상태에서도 보낸다고 정했다. 일정 알림도 부모가 승인한 것이다.
- 연관 설계 — `Assistant.due_alerts()` · plan.md Phase 2

### Dec-11. 날짜 계산은 비서가 하고 코드는 지난 시각인지만 검사
- 영향도: local · 출처: ai-selected
- 문제 — "다음 주 화요일"을 날짜로 바꾸는 주체를 정해야 한다.
- 옵션
  - (A) 비서가 메시지의 "지금"을 보고 `due_date`를 `YYYY-MM-DD`로 넘긴다. 코드는 알림 시각이 지났는지만 검사한다
  - (B) 코드가 한국어 날짜 표현을 해석한다
- 선택 — A
- 근거 — 날짜 표현은 형식이 정해져 있지 않다. 출발 시각을 비서가 정하고 코드가 지난 시각을 막는 기존 방식과 같다.
- 연관 설계 — `schedule_alert`, `alert_time()` · plan.md Phase 2

### Dec-12. 같은 내용·같은 날짜의 알림은 다시 묻지 않음
- 영향도: local · 출처: ai-selected
- 문제 — 비서가 같은 알림을 두 번 물을 수 있다.
- 옵션
  - (A) 같은 `alert_key`의 질문이 답을 기다리는 중이거나 같은 키의 알림이 예약돼 있으면 "코드 검사로 묻지 않음"으로 돌려보낸다
  - (B) 프롬프트로만 막는다
- 선택 — A
- 근거 — 묻기 전에 코드가 검사하는 기존 방식(`_candidate_approval`)을 따른다. 재촉하지 않는다는 spec 불변성과 같다.
- 연관 설계 — `Assistant._alert_approval()`, `Store.has_pending_question()`, `Store.has_scheduled_alert()` · plan.md Phase 2

### Dec-13. 알림 멈추기는 내용이 겹치는 알림이 하나일 때만 실행
- 영향도: local · 출처: ai-selected
- 문제 — "낮잠 이불"과 저장된 "낮잠 이불 챙기기"처럼 이름이 조금 다를 수 있다.
- 옵션
  - (A) 공백을 뺀 이름이 서로 포함 관계인 예약 알림이 하나면 멈춘다. 없거나 둘 이상이면 멈추지 않고 후보 이름을 돌려준다
  - (B) 이름이 정확히 같을 때만 멈춘다
- 선택 — A
- 근거 — 혼잡도 장소 매칭(QA 9번)과 같은 규칙이다. 둘 이상이면 다른 알림을 잘못 멈출 수 있어 고르지 않는다.
- 연관 설계 — Dec-5 · `stop_alert` · plan.md Phase 2

### Dec-14. 일정 알림은 `tick`에서 출발 알림 다음에 보임
- 영향도: local · 출처: ai-selected
- 문제 — 일정 알림을 보여 줄 곳을 정해야 한다.
- 옵션
  - (A) `Assistant.due_alerts(now)`를 따로 두고 `cli tick`과 `chat /tick`이 출발 알림 다음에 `[일정 알림] 내용 — MM-DD HH:MM`으로 보인다
  - (B) `due_reminders`가 두 종류를 함께 돌려준다
- 선택 — A
- 근거 — `due_reminders`는 보낸 장소를 다녀온 곳으로 기록한다. 일정 알림이 그 흐름을 타면 안 된다.
- 연관 설계 — Dec-3 · `Assistant.due_alerts()`, `cli._tick()`, `ChatSession._tick()` · plan.md Phase 3

### Dec-15. 멈춘 질문과 질문 카드의 이름 칸에 알림 내용을 담음
- 영향도: local · 출처: ai-selected
- 문제 — `PausedCall.place_name`과 `Question.place_name`은 장소 이름 칸이다. 일정 알림에는 장소가 없다.
- 옵션
  - (A) 칸 이름은 그대로 두고 알림 내용(예: 체육복)을 담는다
  - (B) 칸 이름을 `label`로 바꾼다
- 선택 — A
- 근거 — 이름을 바꾸면 테이블과 기존 테스트가 함께 바뀐다. 화면은 이 칸을 카드 제목 아래 첫 줄로 보여 주므로 내용이 들어가도 읽힌다.
- 연관 설계 — `Assistant._check_question()`, `question_card()` · plan.md Phase 2
