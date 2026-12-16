# 출발 알림 취소

## 1. Context

### 의도
부모가 등록한 출발 알림을 말로 취소하면 그 알림이 울리지 않는다.

### 배경
- 심사 기준 통제·추적(10점)에 "거절·취소가 반영됨"이 있다.
- 지금은 거절(패스, 다시 보지 않기)만 되고, 등록한 출발 알림을 취소하는 기능이 없다.
- 어린이집 알림은 `stop_alert`로 멈출 수 있다.

### 외부 제약
- 도구 목록은 모델 입력이다. 재생 장면 녹화 응답은 제출 직전 재녹화 때 다시 맞춘다.

### 도메인 불변성
- 취소한 출발 알림은 출발 시각이 지나도 울리지 않는다. 울리면 부모가 취소한 나들이를 다시 권한다. `[사용자확인]`
- 알림이 여러 개 겹치면 하나를 골라 취소하지 않는다. 잘못 취소하면 부모가 출발을 놓친다. `[코드추론]`
- 이미 보낸 출발 알림은 취소 대상이 아니다. 보낸 뒤에는 울릴 알림이 없다. `[코드추론]`

### 기존 코드의 함정
해당 없음

## 2. Scope
- In: `cancel_departure` 도구, `ReminderStatus.CANCELED`, `Reminder.cancel`, 프롬프트 한 줄, 채팅 도구 이름표.
- Out: 출발 알림을 캘린더 파일로 내보내기. 취소를 끝낸 뒤 시간을 보고 정한다. → 7-1

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 출발 알림 취소 | 4-1~4-5 통과 | done |

정비 해당 없음 — 도구 하나와 상태 하나를 더한다. 기존 분기를 고치지 않는다.

### Phase 1. 출발 알림 취소 (Dec-1~4)

구현 대상 파일

| 파일 | 바꿀 것 |
|---|---|
| `airang/domain.py` | `ReminderStatus.CANCELED = "취소됨"`, `Reminder.cancel()` |
| `airang/assistant/record_tools.py` | `cancel_departure(place_name)` |
| `airang/assistant/tools.py` | `TOOL_ORDER`에 `cancel_departure`를 `stop_alert` 다음에 넣는다 |
| `airang/chat_screen.py` | `TOOL_LABELS`에 "출발 알림 취소" |
| `airang/assistant/prompt.py` | 기억과 프로필에 취소 규칙 한 줄 |

비즈니스 로직
- 예약된 출발 알림 중 장소 이름이 겹치는 것을 찾는다. 띄어쓰기는 `normalize_place_name`으로 무시한다.
- 맞는 것이 없으면 "등록된 출발 알림 중 맞는 것이 없습니다."를 돌려준다.
- 둘 이상이면 취소하지 않고 "어느 알림인지 부모에게 물어보세요: {장소} {MM-DD HH:MM}, …"를 돌려준다.
- 하나면 상태를 "취소됨"으로 바꿔 저장하고 "{장소} {MM-DD HH:MM} 출발 알림을 취소했습니다."를 돌려준다.

코드 스니핏
```python
    @tool
    def cancel_departure(place_name: str) -> str:
        """부모가 취소해 달라고 한 출발 알림을 취소한다. 승인 없이 바로 취소한다."""
        key = normalize_place_name(place_name)
        matched = [it for it in deps.store.list_scheduled_reminders()
                   if key in it.place_key or it.place_key in key]
        if not matched:
            return "등록된 출발 알림 중 맞는 것이 없습니다."
        if len(matched) > 1:
            return "어느 알림인지 부모에게 물어보세요: " + ", ".join(
                f"{it.place_key} {it.departure_at:%m-%d %H:%M}" for it in matched)
        reminder = matched[0]
        reminder.cancel()
        deps.store.save_reminder(reminder)
        return f"{reminder.place_key} {reminder.departure_at:%m-%d %H:%M} 출발 알림을 취소했습니다."
```

프롬프트 문장: "부모가 등록한 출발 알림을 취소해 달라고 하면 cancel_departure로 취소한다."

## 4. Verification

### Phase 1
#### 취소 도구
- [x] 4-1. [NEW] 이름이 겹치는 예약 출발 알림이 하나면 승인 없이 취소하고, 예약 목록에서 빠진다.
- [x] 4-2. [NEW] 맞는 알림이 없으면 맞는 것이 없다고 알리고 아무것도 취소하지 않는다.
- [x] 4-3. [NEW] 맞는 알림이 둘 이상이면 취소하지 않고 장소와 출발 시각을 모두 돌려준다.
- [x] 4-4. [NEW] 취소한 알림은 출발 시각이 지나도 울리지 않는다(`tick`).
- [x] 4-5. [NEW] 취소 도구는 승인 질문 대상이 아니고, 프롬프트에 취소 규칙이 있다.

### 수동 확인
- [x] 실제 모드: 출발 알림을 [등록]한 뒤 "서울숲공원 출발 알림 취소해 줘"를 보내면 취소했다는 답이 나오고, 출발 시각 뒤 `tick`에서 알림이 오지 않는다. 실행 기록에 `cancel_departure` 호출이 남는다. 2026-12-16 통과: 12-19 11시 서울숲공원 도착 요청 → [등록] → "서울숲공원 출발 알림 취소해 줘" → "출발 알림을 취소했어요" 답, 저장소 상태 "취소됨", 12-19 11:00 `tick`에서 알림 없음.

## 5. Prerequisites
- `.env`에 `OPENAI_API_KEY`가 있다.

## 6. Glossary
- 출발 알림 취소: 예약된 출발 알림의 상태를 "취소됨"으로 바꾸는 것. 코드는 `Reminder.cancel`.

## 7. Backlog
- 7-1. 출발 알림을 `.ics` 캘린더 파일로 내보내기 — 출처: 사용자 대화(2026-12-16, 시간이 남으면 진행)
