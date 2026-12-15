# 예약 시각 자동 실행

## 1. Context

### 의도
부모가 정한 추천 시각(기본 토요일 08:00)과 탐색 시각(기본 수요일 20:00)이 되면, chat이 켜져 있는 동안 명령 없이 추천·탐색이 돈다. 출발 알림과 일정 알림도 시각이 되면 저절로 뜬다 (Dec-1).

### 배경
- 지금은 추천·탐색을 `/run`, 알림을 `/tick`으로 직접 쳐야 한다.
- 추천 시각은 대화로 바꿀 수 있다(`update_recommend_time`). 바꾼 시각이 실제로 쓰이는 곳은 이번 작업이 처음이다.
- 혼잡도 예측은 약 12시간 앞까지만 나온다. 당일 아침에 추천이 돌면 실제 혼잡도로 추천한다.

### 외부 제약
- 마감 2026-12-21 20:00.
- 대회 최소 범위: "예약 시각 등 이벤트를 하나 이상 받습니다. 실시간 연동과 로컬 이벤트 재생을 똑같이 인정합니다."

### 도메인 불변성
- 같은 예약 시각의 실행은 한 번만 돈다. 두 번 돌면 같은 추천 카드가 두 번 뜬다. [사용자확인]
- 예약 시각이 지난 지 1시간이 넘으면 그 예약은 돌지 않는다. 지난 주말 추천이 월요일에 뜨면 쓸모가 없다. [코드추론] (Dec-3)
- 프로필이 없거나 알림이 꺼져 있으면 예약 실행은 비서를 부르지 않는다. 기존 `check_scheduled_run` 규칙이다. [코드추론]

### 기존 코드의 함정
#### 함정 1.
- 현재 코드: `airang/chat.py` `ChatSession._tick`
- 왜 문제인가: 할 일이 없으면 "보낼 알림이 없습니다."를 출력한다. 자동 확인에 그대로 쓰면 30초마다 이 줄이 뜬다.
- → 신규는: 알림을 보여 주는 부분을 따로 떼어 낸다. 자동 확인은 보여 줄 것이 있을 때만 출력하고, `/tick`만 "없습니다"를 출력한다.
- 기존 코드: `/tick` 동작은 그대로 둔다.

## 2. Scope
- In
  - 예약 시각이 된 추천·탐색을 찾아 한 번만 돌리는 판단과 실행 기록
  - chat의 흐르는 시계와 `/now` 기준 옮기기
  - chat 입력 중 30초마다 할 일을 확인해 저절로 실행
- Out
  - chat이 꺼져 있을 때 실행 → 7-1
  - CLI 단발 명령(`tick`)에서 예약 실행 → 7-2

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 예약 실행 판단과 기록 | 4-1, 4-2 통과 | todo |
| 2 | chat의 흐르는 시계와 자동 확인 | 4-3, 4-4 통과 | todo |
| 3 | 입력 중 저절로 실행 | 수동 확인 통과 | todo |

정비 해당 없음 — 새 메서드와 새 테이블을 더하는 것으로 들어간다. `_tick`에서 보여 주는 부분을 떼는 것은 Phase 2 안의 첫 refactor 커밋으로 한다.

### Phase 1. 예약 실행 판단과 기록
| 파일 | 변경 |
|---|---|
| `airang/domain.py` | `Schedule.latest_runs(now)`: 종류별 가장 최근 예약 시각을 돌려준다 |
| `airang/store.py` | `scheduled_runs` 테이블, `get_last_run(kind)`, `save_last_run(kind, at)` |
| `airang/assistant/runner.py` | `Assistant.due_runs(now)`: 돌 차례인 종류를 기록하고 돌려준다. `Assistant.has_due(now)`: 기록 없이 할 일이 있는지만 본다 |

비즈니스 로직
1. 종류마다 가장 최근 예약 시각 `slot`을 구한다. `slot`은 지금 이하이다.
2. `now - slot`이 1시간 이하이고, 마지막 실행이 없거나 `slot`보다 앞이면 돌 차례다.
3. `due_runs`는 돌 차례인 종류의 마지막 실행을 `slot`으로 남긴 뒤 돌려준다 (Dec-4).

```python
RUN_GRACE = timedelta(hours=1)

def latest_runs(self, now: datetime) -> dict[str, datetime]:
    return {"search": _latest(self.search_weekday, self.search_time, now),
            "recommend": _latest(self.recommend_weekday, self.recommend_time, now)}

def due_runs(self, now: datetime) -> list[str]:
    store = self._deps.store
    due = [kind for kind, slot in store.get_schedule().latest_runs(now).items()
           if now - slot <= RUN_GRACE and (store.get_last_run(kind) or slot - WEEK) < slot]
    for kind in due:
        store.save_last_run(kind, store.get_schedule().latest_runs(now)[kind])
    return due
```

### Phase 2. chat의 흐르는 시계와 자동 확인
| 파일 | 변경 |
|---|---|
| `airang/chat.py` | `ChatSession(clock=None)`: 시계를 넘기면 "지금"이 흐른다. `/now`는 차이를 바꾼다. `check_due()`: 때가 된 알림을 보여 주고 예약 실행을 돌린다. 할 일이 없으면 아무것도 출력하지 않는다 |

### Phase 3. 입력 중 저절로 실행
| 파일 | 변경 |
|---|---|
| `airang/chat_screen.py` | `run_chat`: 30초마다 `has_due`를 보는 스레드. 할 일이 있으면 입력창을 닫고 `check_due()`를 부른 뒤, 치던 글자를 채워 입력창을 다시 연다 (Dec-5) |

## 4. Verification

### Phase 1
#### 예약 실행 판단
- [ ] 4-1. 예약 시각이 지나고 1시간 안이면 한 번만 돌 차례가 되고, 1시간이 넘거나 이미 돌았으면 돌지 않는다
  - 토 08:00 예약, 지금 토 08:00 → 추천
  - 지금 토 09:00 → 추천, 지금 토 09:01 → 없음
  - 지금 토 07:59 → 없음
  - 한 번 돈 뒤 같은 시각 → 없음, 다음 주 토 08:00 → 추천
- [ ] 4-2. 할 일 확인은 기록을 남기지 않고, 때가 된 알림이나 예약 실행이 있으면 참이다

### Phase 2
#### chat 시계와 자동 확인
- [ ] 4-3. 시계를 넘기면 "지금"이 흐르고, `/now`로 옮긴 시각부터 다시 흐른다
- [ ] 4-4. 자동 확인은 때가 된 알림 줄을 보여 주고 예약 추천을 돌리며, 할 일이 없으면 아무것도 출력하지 않는다

### 수동 확인
실제 모드, 임시 DB로 chat을 띄워 확인한다.
#### 자동 실행
- [ ] `/now <토요일> 07:59` 뒤 아무것도 치지 않고 기다리면, 1분 안에 추천이 돌아 출발 알림 카드가 뜬다.
- [ ] 카드에 답하면 입력창으로 돌아온다. 같은 시각에 추천이 다시 돌지 않는다.
- [ ] 글자를 치던 중에 추천이 돌면, 다시 열린 입력창에 치던 글자가 남아 있다.
- [ ] 출발 알림을 등록하고 출발 시각 1분 전으로 `/now`를 옮기면, 기다리기만 해도 `[출발 알림]` 줄이 뜬다.
- [ ] 할 일이 없을 때는 기다려도 화면에 아무것도 뜨지 않는다.

## 5. Prerequisites
- 실제 모드 수동 확인에 OpenAI, 서울 열린데이터, 날씨 키가 필요하다.

### 배포 전 작업
없음

## 6. Glossary
- 예약 실행: 저장된 요일과 시각에 도는 탐색(`search`)과 추천(`recommend`).

## 7. Backlog
- 7-1. chat이 꺼져 있을 때도 예약 실행 — 텔레그램이나 상시 실행 프로그램 필요 — 출처: Scope Out
- 7-2. CLI 단발 `tick` 명령에서 예약 실행 — 출처: Scope Out
