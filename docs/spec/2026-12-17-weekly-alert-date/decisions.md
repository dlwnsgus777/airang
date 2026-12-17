# Decisions

### Dec-1. 매주 알림을 보내면 보내는 날도 알림 시각과 같은 주 수만큼 미룬다
- 영향도: local · 출처: ai-selected
- 문제: `Alert.fire()`가 매주 알림의 `notify_at`만 한 주씩 미루고 `due_date`는 첫 주 날짜로 둔다. 알림 문장(`schedule_alert_lines`)은 `due_date`로 날짜를 쓰므로 둘째 주부터 지난 날짜가 나온다.
- 옵션:
  - (A) `fire()`에서 `due_date`도 같은 주 수만큼 미룬다
  - (B) 알림 문장에서 `notify_at`으로 날짜를 다시 계산한다
- 선택: (A)
- 근거: `due_date`는 "보내는 날"이다(t12a Glossary). 다음 보내는 날로 저장해야 DB 값과 문장이 맞는다. `store.save_alert`는 이미 `due_date`를 함께 고쳐 쓴다.
- 연관 설계: plan.md Phase 1, `2026-12-14-t12a-schedule-alert` Backlog 7-6

### Dec-2. `read_file` 진행 줄은 "안내 확인"으로 보인다
- 영향도: local · 출처: ai-selected
- 문제: 비서가 스킬 파일을 읽을 때 진행 줄이 `· read_file 중…`으로 영어 도구 이름 그대로 나온다.
- 옵션:
  - (A) `TOOL_LABELS`에 `"read_file": "안내 확인"`을 더한다
  - (B) `read_file` 진행 줄을 숨긴다
- 선택: (A)
- 근거: 다른 진행 줄처럼 무엇을 하는지 보인다. 비서가 읽는 것은 스킬 안내 파일이다. 다른 Deep Agents 기본 도구는 이번 확인에서 나오지 않아 넣지 않는다.
- 연관 설계: plan.md Phase 2
