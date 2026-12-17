# T12a 어린이집·유치원 일정 알림

> 부모가 "다음 주 화요일에 체육복 보내야 해", "매주 금요일에 낮잠 이불 챙겨"처럼 말하면 비서가 일정 알림 등록을 묻는다. 부모가 [등록]을 누르면 알림 시각에 `tick` 화면에 알림이 나온다. 매주 알림은 매주 반복되고, 부모가 멈추라고 하면 멈춘다.

---

## 1. Context

### 배경

- spec T12는 크기 L이라 T12a(일정 알림)와 T12b(알림장)로 나눴다(Dec-1). 이 계획은 T12a다.
- T12b는 알림장 문장에서 준비물 목록을 만들고, 이 계획의 `schedule_alert`로 알림을 제안한다.
- 지금 승인과 알림은 나들이 장소에만 있다. 후보 추가(`propose_candidate`)와 출발 알림(`schedule_departure`)이 승인 도구다.
- 승인 도구를 부르면 `HumanInTheLoopMiddleware`가 멈춘다. 코드가 `_check_question()`에서 검사하고 질문을 만든다. 부모가 답하면 `Assistant.answer()`가 `Command(resume=...)`로 이어 간다.
- 시각이 된 출발 알림은 부모가 `tick`(CLI)이나 `/tick`(chat)을 부를 때 나온다.
- 텔레그램(T7~T9)은 맨 마지막으로 미뤘다(Dec-2). 일정 알림도 지금은 `chat`과 CLI에서만 보인다.

### 외부 제약

- Gemini 무료 등급은 모델마다 하루 20회 요청 한도가 있다. 자동 테스트는 가짜 모델(`FakeChatModel`)로 돌린다.
- "외부 행동 전 승인"은 대회 필수 조건이다. 알림 등록은 승인 뒤에만 실행한다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 일정 알림은 부모가 [등록]을 누른 뒤에만 등록된다 | 외부 행동 전 승인 요건을 어긴다 | `[문서]` |
| 부모가 알림 시각을 말하지 않으면 보내는 날 전날 20:00에 알린다. 전날 20:00이 지났으면 당일 07:30에 알린다. 둘 다 지났으면 등록하지 않는다 | 준비할 시간이 없는 알림이나 이미 지난 알림이 나간다 | `[사용자확인]` |
| 매주 알림은 전날 20:00이 지났으면 다음 주 전날 20:00부터 시작한다 | 첫 회차만 당일 아침에 오고 다음 회차부터 전날 저녁에 와서 시각이 흔들린다 | `[사용자확인]` |
| 부모가 말한 알림 시각이 지났으면 등록하지 않는다 | 이미 지난 알림이 등록된다 | `[사용자확인]` |
| 일정 알림 질문은 알림 시각까지만 유효하다. 지난 뒤 [등록]은 실행하지 않는다 | 지난 시각의 알림이 등록된다 | `[코드추론]` |
| 매주 알림은 보낸 뒤 다음 주 같은 요일·시각으로 넘어가고, 한 번 알림은 보낸 뒤 다시 나오지 않는다 | 알림이 반복되지 않거나 같은 알림이 두 번 나온다 | `[문서]` |
| 부모가 멈추라고 한 알림은 승인 없이 바로 멈추고 다시 나오지 않는다 | 부모가 그만 받겠다고 한 알림이 계속 나온다 | `[사용자확인]` |
| 일정 알림을 보내거나 거절해도 장소 후보, 다녀온 곳, 기억은 바뀌지 않는다 | "체육복"이 장소 후보가 되거나 거절한 장소로 30일·영원히 막힌다 | `[코드추론]` |
| 같은 내용·같은 보내는 날짜의 알림은 답을 기다리는 중이거나 이미 예약돼 있으면 다시 묻지 않는다 | 같은 알림을 두 번 묻는다 | `[코드추론]` |
| 출발 알림의 동작은 바뀌지 않는다 | 이미 동작하는 나들이 흐름이 깨진다 | `[사용자확인]` |

### 기존 패턴

- 승인 질문은 `Assistant._check_question()`이 도구 이름으로 갈라 `_departure_approval()`이나 `_candidate_approval()`을 부른다. 막을 이유가 있으면 `"코드 검사로 묻지 않음: {이유}"`로 돌려보낸다 — `airang/assistant/runner.py`
- 승인 도구는 실행될 때 `Store.find_approved(kind, target)`로 승인을 찾는다. 없으면 `NOT_APPROVED`를 돌려준다 — `airang/assistant/tools.py` `schedule_departure`
- 도메인 객체는 승인을 받아 만들고 승인을 검사한다: `Reminder.schedule(approval)` → `approval.ensure_approved_for(...)` — `airang/domain.py`
- 승인 대상 키와 만료: `ApprovalRequest.for_departure(place_name, departure_at, now)`는 만료를 출발 시각으로 둔다.
- 저장소는 `SCHEMA`에 `CREATE TABLE IF NOT EXISTS`로 테이블을 더하고 `save_*`·`list_*`를 둔다 — `airang/store.py`
- 이름 겹침 판단은 공백을 뺀 이름이 서로 포함되는지로 한다 — `airang/tools/crowd.py` `_overlapping()`

### 기존 코드의 함정

#### 함정 1. 보낸 알림을 다녀온 장소로 기록함

**현재 코드**
- `airang/assistant/runner.py` `due_reminders()` — 보낸 출발 알림마다 장소 후보를 만들고 `mark_visited()`를 부른다.

**왜 문제인가**: 일정 알림이 이 흐름을 타면 "체육복"이 장소 후보가 되고 30일 동안 막힌다.

**→ 신규는**: `due_alerts(now)`를 따로 만든다. 장소 후보와 방문 기록을 건드리지 않는다(Dec-14).

**기존 코드**: 고치지 않는다. 출발 알림에는 맞는 동작이다. Dec-3

#### 함정 2. 모든 거절을 장소 거절로 기록함

**현재 코드**
- `airang/assistant/runner.py` `answer()` — 종류와 상관없이 거절이면 `_apply_rejection(paused.place_name, ...)`을 부른다.
- `airang/assistant/runner.py` `_apply_rejection()` — 후보를 만들고 패스·다시 보지 않기와 기억 한 줄을 남긴다.

**왜 문제인가**: 체육복 알림에 [이번엔 패스]를 누르면 "체육복"이 이번 주기 동안 거절한 장소가 된다.

**→ 신규는**: `answer()`에서 일정 알림이면 `_apply_rejection()`을 부르지 않는다(Dec-7).

**기존 코드**: 출발 알림 거절도 장소 거절로 남는 동작은 고치지 않는다. 이번 범위 밖이다. → 7-3

#### 함정 3. 도구 이름이 출발 알림이 아니면 모두 후보 질문으로 처리함

**현재 코드**
- `airang/assistant/runner.py` `_check_question()` — `args["place_name"]`을 먼저 읽고, `schedule_departure`가 아니면 `_candidate_approval()`로 보낸다.

**왜 문제인가**: `schedule_alert`는 `place_name` 인자가 없어 `KeyError`가 나거나 후보 질문으로 처리된다.

**→ 신규는**: 
1. 도구 이름 `schedule_alert`를 먼저 갈라 `_alert_approval()`로 보낸다.
2. 질문 이름 칸에는 `args["text"]`를 담는다(Dec-15).

**기존 코드**: 출발 알림과 후보 분기는 그대로 둔다. Dec-3

#### 함정 4. 같은 승인으로 도구가 두 번 실행될 수 있음

**현재 코드**
- `airang/store.py` `find_approved()` — 같은 종류·대상의 가장 최근 승인을 돌려준다. 승인을 쓴 뒤에도 표시하지 않는다.

**왜 문제인가**: 비서가 `schedule_alert`를 같은 인자로 다시 부르면 같은 알림이 두 개 저장된다.

**→ 신규는**: `Alert`에 `approval_id`를 저장한다. `schedule_alert`는 그 승인으로 만든 알림이 이미 있으면 새로 만들지 않고 "이미 등록했습니다"를 돌려준다.

**기존 코드**: 출발 알림은 고치지 않는다. 이번 범위 밖이다. → 7-4

#### 함정 5. 답을 기다리는 질문 검사가 후보 추가에만 있음

**현재 코드**
- `airang/store.py` `has_pending_question(name, now)` — 종류를 `CANDIDATE_ADD`로 고정해 검사한다.

**왜 문제인가**: 같은 일정 알림 질문을 답을 기다리는 동안 또 만들 수 있다.

**→ 신규는**: `has_pending_question(target, now, kind=ApprovalKind.CANDIDATE_ADD)`로 종류를 받게 한다. 일정 알림은 `alert_key`와 `SCHEDULE_ALERT`로 부른다. 기존 호출은 바꾸지 않는다.

**기존 코드**: 기본값으로 기존 동작을 유지한다. Dec-12

#### 함정 6. CLI 질문 줄이 출발 알림이 아니면 모두 [추가]로 보임

**현재 코드**
- `airang/cli.py` `_print_question()` — `DEPARTURE`면 "등록", 아니면 "추가"를 첫 버튼으로 적고 "패스/다시보지않기"를 늘 붙인다.

**왜 문제인가**: 일정 알림 질문에 누를 수 없는 [추가]와 [다시 보지 않기]가 안내된다.

**→ 신규는**: 버튼 안내를 `Answer.fits(question.kind)`로 만든다.

**기존 코드**: 함께 고친다. 후보·출발 알림 질문의 안내 문구는 지금과 같게 나온다. Dec-7

---

## 2. Scope

- **In**: 일정 알림 승인 종류와 저장, 기본 알림 시각 계산, `schedule_alert`·`stop_alert` 도구, 승인 질문·거절·만료 처리, `due_alerts`, CLI `tick`·chat `/tick`·질문 안내 표시, 시스템 프롬프트 안내
- **Out**: 알림장 문장에서 준비물 목록 만들기 → 7-1
- **Out**: 텔레그램으로 일정 알림 보내기 → 7-2
- **Out**: 출발 알림 거절이 장소 거절로 남는 동작 정리 → 7-3
- **Out**: 출발 알림 승인 재사용 막기 → 7-4
- **Out**: 등록된 알림 목록 보기 → 7-5

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 일정 알림 도메인과 저장 | 4-1 통과 | done |
| 2 | 승인 질문, 도구, 보내기 | 4-2 통과, 4-0 통과 | done |
| 3 | 화면과 프롬프트 | 4-3 통과, 4-0 통과 | done |

정비 해당 없음 — 새 승인 종류와 새 테이블을 더하고, 기존 분기 세 곳(`_check_question()`, `answer()`, 화면의 `tick`)에 일정 알림 갈래만 더한다(Dec-3).

### Phase 1. 일정 알림 도메인과 저장

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/domain.py` | `ApprovalKind.SCHEDULE_ALERT`, `Answer.fits()` 확장, `alert_key()`, `alert_time()`, `ApprovalRequest.for_alert()`, `AlertStatus`, `Alert` |
| `airang/store.py` | `alerts` 테이블, `save_alert()`, `list_scheduled_alerts()`, `has_alert_for_approval()`, `has_scheduled_alert()`, `has_pending_question()`의 `kind` 인자 |

**비즈니스 로직**

- `alert_time(due_date, weekly, alert_at, now)`가 알림 시각을 정한다.
  - `alert_at`이 있으면 그 시각이다. 지났으면 `None`이다.
  - 한 번 알림: 전날 20:00이 지금보다 뒤면 그 시각이다. 아니면 당일 07:30이 지금보다 뒤면 그 시각이다. 둘 다 아니면 `None`이다.
  - 매주 알림: 전날 20:00이 지금보다 뒤가 될 때까지 7일씩 미룬다.
- `ApprovalRequest.for_alert(text, due_date, notify_at, now)`는 대상 키를 `alert_key(text, due_date)`로, 만료를 `notify_at`으로 둔다(Dec-6, Dec-8).
- `Alert.schedule(approval, text, due_date, weekly)`는 승인을 검사하고 알림 시각을 `approval.expires_at`으로 둔다.
- `Alert.fire(now)`: 매주 알림은 `notify_at`을 지금보다 뒤가 될 때까지 7일씩 미룬다(Dec-9). 한 번 알림은 `SENT`가 된다.
- `Alert.stop()`은 `STOPPED`가 된다.
- `Answer.fits()`: `REGISTER`는 `DEPARTURE`와 `SCHEDULE_ALERT`에 맞는다. `NEVER`는 `SCHEDULE_ALERT`에 맞지 않는다(Dec-7).

**코드 스니핏**

```python
# airang/domain.py
EVENING_BEFORE = time(20, 0)
SAME_MORNING = time(7, 30)
WEEK = timedelta(days=7)


class ApprovalKind(StrEnum):
    CANDIDATE_ADD = "후보 추가"
    DEPARTURE = "출발 알림"
    SCHEDULE_ALERT = "일정 알림"


class Answer(StrEnum):
    ...
    def fits(self, kind: ApprovalKind) -> bool:
        if self == Answer.ADD:
            return kind == ApprovalKind.CANDIDATE_ADD
        if self == Answer.REGISTER:
            return kind in (ApprovalKind.DEPARTURE, ApprovalKind.SCHEDULE_ALERT)
        if self == Answer.NEVER:
            # 다시 보지 않기는 장소를 영원히 빼는 버튼이라 준비물 알림에는 없다
            return kind != ApprovalKind.SCHEDULE_ALERT
        return True


def alert_key(text: str, due_date: date) -> str:
    return f"{normalize_place_name(text)}@{due_date.isoformat()}"


def alert_time(due_date: date, weekly: bool, alert_at: datetime | None, now: datetime) -> datetime | None:
    now = require_kst(now)
    if alert_at is not None:
        # 부모가 말한 시각이 지났으면 등록하지 않는다
        return require_kst(alert_at) if require_kst(alert_at) > now else None
    evening = datetime.combine(due_date - timedelta(days=1), EVENING_BEFORE, KST)
    if weekly:
        # 매주 알림은 언제나 전날 저녁에 온다
        while evening <= now:
            evening += WEEK
        return evening
    if evening > now:
        return evening
    morning = datetime.combine(due_date, SAME_MORNING, KST)
    return morning if morning > now else None


@dataclass
class ApprovalRequest:
    ...
    @classmethod
    def for_alert(cls, text: str, due_date: date, notify_at: datetime, now: datetime) -> "ApprovalRequest":
        # 알림 시각이 지난 승인은 쓸모가 없어 알림 시각에 만료된다
        return cls(ApprovalKind.SCHEDULE_ALERT, alert_key(text, due_date), require_kst(now), require_kst(notify_at))


class AlertStatus(StrEnum):
    SCHEDULED = "예약됨"
    SENT = "보냄"
    STOPPED = "멈춤"


@dataclass
class Alert:
    text: str
    due_date: date
    notify_at: datetime
    weekly: bool
    approval_id: int
    status: AlertStatus = AlertStatus.SCHEDULED
    id: int | None = None

    @classmethod
    def schedule(cls, approval: ApprovalRequest, text: str, due_date: date, weekly: bool) -> "Alert":
        # 부모가 [등록]을 누른 같은 내용·같은 날짜의 승인이 있어야 등록된다
        approval.ensure_approved_for(ApprovalKind.SCHEDULE_ALERT, alert_key(text, due_date))
        return cls(text=text, due_date=due_date, notify_at=approval.expires_at, weekly=weekly,
                   approval_id=approval.id)

    def fire(self, now: datetime) -> None:
        if not self.weekly:
            self.status = AlertStatus.SENT
            return
        # 놓친 회차는 다시 보여 주지 않고 지금 뒤의 가장 가까운 주로 넘어간다
        while self.notify_at <= require_kst(now):
            self.notify_at += WEEK

    def stop(self) -> None:
        self.status = AlertStatus.STOPPED
```

```python
# airang/store.py — SCHEMA에 추가
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due_date TEXT NOT NULL,
    notify_at TEXT NOT NULL, weekly INTEGER NOT NULL, approval_id INTEGER NOT NULL, status TEXT NOT NULL
);

class Store:
    def save_alert(self, alert: Alert) -> None:
        values = (alert.text, alert.due_date.isoformat(), alert.notify_at.isoformat(), int(alert.weekly),
                  alert.approval_id, alert.status.value)
        if alert.id is None:
            cursor = self._conn.execute(
                "INSERT INTO alerts (text, due_date, notify_at, weekly, approval_id, status) "
                "VALUES (?, ?, ?, ?, ?, ?)", values)
            alert.id = cursor.lastrowid
        else:
            self._conn.execute(
                "UPDATE alerts SET text = ?, due_date = ?, notify_at = ?, weekly = ?, approval_id = ?, status = ? "
                "WHERE id = ?", (*values, alert.id))
        self._conn.commit()

    def list_scheduled_alerts(self) -> list[Alert]:
        rows = self._conn.execute(
            "SELECT * FROM alerts WHERE status = ? ORDER BY notify_at, id", (AlertStatus.SCHEDULED.value,)
        ).fetchall()
        return [self._to_alert(it) for it in rows]

    def has_alert_for_approval(self, approval_id: int) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM alerts WHERE approval_id = ?", (approval_id,)).fetchone() is not None

    def has_scheduled_alert(self, key: str) -> bool:
        return any(alert_key(it.text, it.due_date) == key for it in self.list_scheduled_alerts())

    def has_pending_question(self, name: str, now: datetime,
                             kind: ApprovalKind = ApprovalKind.CANDIDATE_ADD) -> bool:
        target = name if kind == ApprovalKind.SCHEDULE_ALERT else normalize_place_name(name)
        rows = self._conn.execute(
            "SELECT * FROM approvals WHERE kind = ? AND target = ? AND status = ?",
            (kind.value, target, ApprovalStatus.PENDING.value),
        ).fetchall()
        return any(self._to_approval(it).is_pending(now) for it in rows)
```

### Phase 2. 승인 질문, 도구, 보내기

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/tools.py` | `schedule_alert`, `stop_alert` 도구, `APPROVAL_TOOLS`에 `schedule_alert` 추가 |
| `airang/assistant/runner.py` | `_check_question()` 갈래, `_alert_approval()`, `answer()`의 거절·만료·미완료 갈래, `due_alerts()` |

**비즈니스 로직**

- 비서가 `schedule_alert(text, due_date, weekly, message, alert_at="")`를 부르면 멈춘다. `_check_question()`은 도구 이름이 `schedule_alert`면 `_alert_approval()`로 보낸다.
- `_alert_approval(args, now)`의 순서:
  1. `due_date`가 `YYYY-MM-DD`가 아니거나 `alert_at`이 `YYYY-MM-DD HH:MM`이 아니면 형식 오류로 막는다.
  2. `alert_time()`이 `None`이면 "이미 지난 시각"으로 막는다.
  3. 같은 `alert_key`의 질문이 답을 기다리는 중이면 "이미 답을 기다리는 알림"으로 막는다.
  4. 같은 `alert_key`의 알림이 예약돼 있으면 "이미 등록된 알림"으로 막는다.
  5. 승인 요청을 `for_alert()`로 만든다. 질문 문장은 비서 문장 아래에 `알림 MM/DD(요일) HH:MM` 줄을 붙인다. 매주면 줄 끝에 ` · 매주`를 붙인다.
- `answer()`:
  - 일정 알림이면 거절해도 `_apply_rejection()`을 부르지 않는다.
  - 일정 알림이 만료됐으면 `EXPIRED_DEPARTURE`("이미 지난 시각입니다.")로 알린다.
  - [등록] 뒤 그 승인으로 만든 알림이 없으면 미완료(`ALERT_MISSING`)로 기록한다.
- `schedule_alert` 도구가 승인 뒤 실행되면 `find_approved(SCHEDULE_ALERT, alert_key(...))`로 승인을 찾는다. 승인이 없으면 `NOT_APPROVED`다. 그 승인으로 만든 알림이 이미 있으면 "이미 등록했습니다"다. 아니면 `Alert.schedule()`로 저장한다.
- `stop_alert(text)`는 승인 없이 실행된다. 예약 알림 중 이름이 겹치는 것이 하나면 멈춘다. 없으면 "등록된 알림 중 맞는 것이 없습니다", 둘 이상이면 후보 이름을 돌려주고 멈추지 않는다(Dec-13).
- `due_alerts(now)`: 알림 시각이 지금 이하인 예약 알림을 보여 줄 값으로 복사해 돌려준다. 원본은 `fire(now)`하고 저장한다. 알림 끔 상태를 보지 않는다(Dec-10).

**코드 스니핏**

```python
# airang/assistant/tools.py
APPROVAL_TOOLS = ("propose_candidate", "schedule_departure", "schedule_alert")


    @tool
    def schedule_alert(text: str, due_date: str, weekly: bool, message: str, alert_at: str = "") -> str:
        """어린이집·유치원 일정이나 준비물 알림을 등록하자고 묻는다. 부모가 [등록]을 눌러야 등록된다.
        text는 챙길 것(예: 체육복), due_date는 보내는 날 'YYYY-MM-DD', weekly는 매주 반복 여부다.
        alert_at은 부모가 알림 시각을 말했을 때만 'YYYY-MM-DD HH:MM'으로 적는다. 비우면 전날 20:00이다.
        message는 부모에게 보일 질문 문장이다."""
        try:
            day = date.fromisoformat(due_date)
        except ValueError:
            return DATE_FORMAT_ERROR
        approval = deps.store.find_approved(ApprovalKind.SCHEDULE_ALERT, alert_key(text, day))
        if approval is None:
            return NOT_APPROVED
        # 같은 승인으로 두 번 등록하지 않는다
        if deps.store.has_alert_for_approval(approval.id):
            return f"{text} 알림은 이미 등록했습니다."
        alert = Alert.schedule(approval, text, day, weekly)
        deps.store.save_alert(alert)
        return f"{text} 알림을 {alert.notify_at:%m-%d %H:%M}에 등록했습니다." + (" 매주 반복합니다." if weekly else "")

    @tool
    def stop_alert(text: str) -> str:
        """부모가 그만 챙겨도 된다고 한 일정 알림을 멈춘다. 승인 없이 바로 멈춘다."""
        key = normalize_place_name(text)
        matched = [it for it in deps.store.list_scheduled_alerts()
                   if key in normalize_place_name(it.text) or normalize_place_name(it.text) in key]
        if not matched:
            return "등록된 알림 중 맞는 것이 없습니다."
        # 둘 이상이면 다른 알림을 잘못 멈출 수 있어 고르지 않는다
        if len(matched) > 1:
            return "어느 알림인지 부모에게 물어보세요: " + ", ".join(it.text for it in matched)
        alert = matched[0]
        alert.stop()
        deps.store.save_alert(alert)
        return f"{alert.text} 알림을 멈췄습니다."
```

```python
# airang/assistant/runner.py
ALERT_MISSING = "일정 알림 등록을 승인했는데 알림이 등록되지 않았습니다."


    def answer(self, approval_id: int, answer: Answer, now: datetime) -> StepResult:
        ...
        except ApprovalExpiredError:
            if approval.kind in (ApprovalKind.DEPARTURE, ApprovalKind.SCHEDULE_ALERT):
                raise ApprovalExpiredError(EXPIRED_DEPARTURE)
            raise
        store.save_approval(approval)
        # 일정 알림 거절은 장소 거절이 아니다
        if not answer.approves and approval.kind != ApprovalKind.SCHEDULE_ALERT:
            self._apply_rejection(paused.place_name, answer, now)
        ...
        if answer == Answer.REGISTER and approval.kind == ApprovalKind.DEPARTURE \
                and not self._reminder_saved(approval):
            result = replace(result, completed=False, incomplete_reason=REMINDER_MISSING)
        if answer == Answer.REGISTER and approval.kind == ApprovalKind.SCHEDULE_ALERT \
                and not store.has_alert_for_approval(approval.id):
            result = replace(result, completed=False, incomplete_reason=ALERT_MISSING)
        return self._recorded(result, now, f"[{answer}] {paused.place_name}")

    def due_alerts(self, now: datetime) -> list[Alert]:
        now = require_kst(now)
        store = self._deps.store
        due = [it for it in store.list_scheduled_alerts() if it.notify_at <= now]
        shown = [replace(it) for it in due]
        for it in due:
            it.fire(now)
            store.save_alert(it)
        return shown

    def _check_question(self, interrupt, state, now, thread_id, ask_candidates):
        args = interrupt.value["args"]
        name = interrupt.value["name"]
        if name == "schedule_alert":
            label = args["text"]
            reason, approval, message = self._alert_approval(args, now)
        elif name == "schedule_departure":
            label = args["place_name"]
            reason, approval, message = self._departure_approval(args, state, now)
        elif not ask_candidates:
            return SEARCH_NO_CANDIDATE, None
        else:
            label = args["place_name"]
            reason, approval, message = self._candidate_approval(args, now, state["messages"])
        ...  # 이후 저장과 Question 생성은 place_name 자리에 label을 넣는다(Dec-15)

    def _alert_approval(self, args, now: datetime) -> tuple[str | None, ApprovalRequest | None, str]:
        store = self._deps.store
        try:
            due_date = date.fromisoformat(args["due_date"])
            alert_at = parse_arrival(args["alert_at"]) if args.get("alert_at") else None
        except ValueError:
            return "날짜·시각 형식 오류", None, ""
        weekly = bool(args.get("weekly"))
        notify_at = alert_time(due_date, weekly, alert_at, now)
        if notify_at is None:
            return "이미 지난 시각", None, ""
        key = alert_key(args["text"], due_date)
        if store.has_pending_question(key, now, ApprovalKind.SCHEDULE_ALERT):
            return "이미 답을 기다리는 알림", None, ""
        if store.has_scheduled_alert(key):
            return "이미 등록된 알림", None, ""
        line = f"알림 {notify_at:%m/%d}({WEEKDAYS[notify_at.weekday()]}) {notify_at:%H:%M}" + (" · 매주" if weekly else "")
        return None, ApprovalRequest.for_alert(args["text"], due_date, notify_at, now), \
            "\n".join([args["message"], line])
```

### Phase 3. 화면과 프롬프트

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/cli.py` | `_tick()`에 일정 알림 줄 추가, `_print_question()` 버튼 안내를 `Answer.fits()`와 `ANSWER_LABELS`로 |
| `airang/chat.py` | `alert_line()`, `ChatSession._tick()`에 일정 알림 줄 추가 |
| `airang/assistant/prompt.py` | 일정 알림과 멈추기 안내 |

**비즈니스 로직**

- `tick` 출력은 출발 알림 줄 다음에 일정 알림 줄을 `[일정 알림] 체육복 — 12-14 20:00`으로 보인다. 매주 알림은 끝에 ` (매주)`를 붙인다.
- chat `/tick`에 보낼 알림이 둘 다 없으면 "보낼 알림이 없습니다."를 보인다.
- 질문 안내 버튼은 `Answer.fits(kind)`가 참인 버튼만 보인다. 후보 추가는 `추가/패스/다시보지않기`, 출발 알림은 `등록/패스/다시보지않기`, 일정 알림은 `등록/패스`다.
- 시스템 프롬프트에 세 줄을 더한다.
  - 부모가 어린이집·유치원 일정이나 준비물을 말하면 `schedule_alert`로 묻는다. `due_date`는 보내는 날이고, 메시지의 "지금"을 보고 날짜로 바꾼다.
  - 부모가 알림 시각을 말했을 때만 `alert_at`을 적는다. "매주"면 `weekly`를 참으로 한다.
  - 부모가 그만 챙겨도 된다고 하면 `stop_alert`로 멈춘다.

**코드 스니핏**

```python
# airang/cli.py
from airang.chat import alert_line, run_chat

ANSWER_LABELS = {it: word for word, it in ANSWER_WORDS.items()}


def _tick(app: Assistant, args, now: datetime) -> int:
    for it in app.due_reminders(now):
        print(f"[출발 알림] {it.place_key} — {it.departure_at:%m-%d %H:%M} 출발")
    for it in app.due_alerts(now):
        print(alert_line(it))
    return 0


def _print_question(question) -> None:
    buttons = "/".join(ANSWER_LABELS[it] for it in Answer if it.fits(question.kind))
    print(f"[질문 {question.approval_id}] {question.place_name} — {question.message} ({buttons})")
```

```python
# airang/chat.py
def alert_line(alert: Alert) -> str:
    return f"[일정 알림] {alert.text} — {alert.notify_at:%m-%d %H:%M}" + (" (매주)" if alert.weekly else "")


    def _tick(self) -> None:
        reminders = self._app.due_reminders(self.now)
        alerts = self._app.due_alerts(self.now)
        if not reminders and not alerts:
            self._show("보낼 알림이 없습니다.")
        for it in reminders:
            self._show(f"[출발 알림] {it.place_key} — {it.departure_at:%m-%d %H:%M} 출발")
        for it in alerts:
            self._show(alert_line(it))
```

---

## 4. Verification

### 4-0. 기존 테스트

1. [x] `[REGRESSION]` `uv run pytest` 전체 — 출발 알림, 후보 질문, chat 화면의 기존 테스트 375개가 그대로 통과한다
2. [x] `[REGRESSION]` `tests/test_runner.py` — `"출발 시각 전에는 출발 알림을 돌려주지 않는다"`
3. [x] `[REGRESSION]` `tests/test_runner.py` — `"출발 시각이 된 출발 알림은 한 번만 돌려주고 보냄으로 바꾼다"`

### 4-1. Phase 1

#### 알림 시각
4. [x] `[NEW]` `tests/test_domain.py` — `"부모가 시각을 말하지 않은 한 번 알림은 전날 20시, 지났으면 당일 7시 30분에 오고 둘 다 지났으면 등록하지 않는다"` (보내는 날 2026-12-22 화)
   - `지금 12-21 19:59 → 12-21 20:00`
   - `지금 12-21 20:00 → 12-22 07:30`
   - `지금 12-22 07:29 → 12-22 07:30`
   - `지금 12-22 07:30 → None`
5. [x] `[NEW]` `tests/test_domain.py` — `"매주 알림은 전날 20시에 오고 이번 주 전날 20시가 지났으면 다음 주 전날 20시부터 시작한다"` (보내는 날 2026-12-18 금)
   - `지금 12-17 19:59 → 12-17 20:00`
   - `지금 12-17 20:00 → 12-24 20:00`
6. [x] `[NEW]` `tests/test_domain.py` — `"부모가 말한 알림 시각이 지나지 않았으면 그 시각을 쓰고 지났으면 등록하지 않는다"` (말한 시각 12-22 07:00)
   - `지금 12-22 06:59 → 12-22 07:00`
   - `지금 12-22 07:00 → None`

#### 승인과 버튼
7. [x] `[NEW]` `tests/test_domain.py` — `"추가는 후보 질문에만, 등록은 출발 알림과 일정 알림 질문에 맞고, 이번엔 패스는 모든 질문에, 다시 보지 않기는 일정 알림을 뺀 질문에 맞는다"`
   - 기존 `test_추가는_후보_질문에만_등록은_출발_알림_질문에만_맞고_거절_버튼_두_개는_둘_다에_맞는다`에 일정 알림 열을 더하고 이 이름으로 바꾼다. 후보 추가·출발 알림 열의 기대값은 그대로다. 테스트는 지우지 않는다.
   - 일정 알림: `추가 → 맞지 않음`, `등록 → 맞음`, `이번엔 패스 → 맞음`, `다시 보지 않기 → 맞지 않음`
8. [x] `[NEW]` `tests/test_domain.py` — `"일정 알림은 같은 내용과 같은 보내는 날짜로 승인된 요청이 있어야 등록되고 알림 시각은 승인 만료 시각이다"`
   - 대기 중 승인 → `NotApprovedError`
   - 승인됐지만 보내는 날짜가 다름 → `NotApprovedError`
   - 승인됨, 같은 내용·날짜 → `notify_at == approval.expires_at`
9. [x] `[NEW]` `tests/test_domain.py` — `"일정 알림 질문은 알림 시각 전에는 답할 수 있고 알림 시각부터는 지난 요청이다"`
   - `알림 12-21 20:00, 답 12-21 19:59 → 승인`
   - `알림 12-21 20:00, 답 12-21 20:00 → ApprovalExpiredError`
10. [x] `[NEW]` `tests/test_domain.py` — `"공백만 다른 내용은 같은 알림 키이고 보내는 날짜가 다르면 다른 키다"`

#### 반복과 멈춤
11. [x] `[NEW]` `tests/test_domain.py` — `"한 번 알림은 보내면 끝나고 매주 알림은 지금 뒤의 가장 가까운 같은 요일 같은 시각으로 넘어간다"`
   - 한 번 알림, `fire(12-21 20:00)` → `SENT`
   - 매주 알림 `12-17 20:00`, `fire(12-17 20:00)` → `12-24 20:00`, `SCHEDULED`
   - 매주 알림 `12-17 20:00`, `fire(12-31 21:00)` → `01-07 20:00`
12. [x] `[NEW]` `tests/test_store.py` — `"예약된 일정 알림만 알림 시각 순서로 조회되고 보냄과 멈춤 알림은 빠진다"`
13. [x] `[NEW]` `tests/test_store.py` — `"일정 알림은 내용, 보내는 날짜, 알림 시각, 매주 여부, 승인 번호가 그대로 저장되고 승인 번호로 이미 등록했는지 알 수 있다"`

### 4-2. Phase 2

#### 승인 질문
14. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림 도구를 부르면 멈추고 비서 문장 아래에 알림 시각 줄을 붙인 일정 알림 질문을 만든다"`
   - 한 번 알림: `알림 12/21(월) 20:00`
   - 매주 알림: `알림 12/17(목) 20:00 · 매주`
15. [x] `[NEW]` `tests/test_runner.py` — `"알림 시각이 이미 지났거나 같은 알림을 기다리는 중이거나 이미 등록된 일정 알림은 묻지 않는다"`
   - 지난 시각 → `"코드 검사로 묻지 않음: 이미 지난 시각"`
   - 같은 키 대기 중 → `"코드 검사로 묻지 않음: 이미 답을 기다리는 알림"`
   - 같은 키 예약됨 → `"코드 검사로 묻지 않음: 이미 등록된 알림"`
   - 날짜 형식 오류 → `"코드 검사로 묻지 않음: 날짜·시각 형식 오류"`

#### 답하기
16. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림 질문에 등록하면 질문 때 정한 알림 시각으로 일정 알림이 저장된다"`
17. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림 질문에 이번엔 패스하면 알림이 저장되지 않고 장소 후보와 기억도 생기지 않는다"`
18. [x] `[NEW]` `tests/test_runner.py` — `"알림 시각이 지난 뒤 일정 알림 질문에 등록하면 실행하지 않고 이미 지난 시각이라고 알린다"`
19. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림 등록을 승인했는데 알림이 저장되지 않으면 그 단계는 미완료다"`

#### 도구
20. [x] `[NEW]` `tests/test_assistant_tools.py` — `"일정 알림 도구는 승인이 없으면 등록하지 않고 같은 승인으로 두 번 부르면 한 번만 등록한다"`
21. [x] `[NEW]` `tests/test_assistant_tools.py` — `"같은 내용이라도 보내는 날짜가 다른 일정 알림은 각자의 승인 시각으로 등록된다"`
22. [x] `[NEW]` `tests/test_assistant_tools.py` — `"알림 멈추기는 이름이 겹치는 예약 알림이 하나일 때만 승인 없이 멈추고 없거나 둘 이상이면 멈추지 않는다"`
   - 예약: `낮잠 이불` → 입력 `낮잠이불` → 멈춤
   - 예약: `낮잠 이불` → 입력 `체육복` → 맞는 알림 없음
   - 예약: `체육복`, `체육복 가방` → 입력 `체육복` → 멈추지 않고 두 이름을 돌려줌

#### 보내기
23. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림은 알림 시각 전에는 나오지 않고 시각이 되면 나오며 매주 알림은 다음 주에 다시 나온다"`
   - 알림 `12-17 20:00`, `due_alerts(12-17 19:59)` → 없음
   - `due_alerts(12-17 20:00)` → 1건, 다시 `due_alerts(12-17 20:00)` → 없음
   - 매주 알림 `due_alerts(12-24 20:00)` → 1건
24. [x] `[NEW]` `tests/test_runner.py` — `"일정 알림을 보내도 장소 후보와 다녀온 곳은 바뀌지 않고 알림 끔 상태에서도 나온다"`
25. [x] `[NEW]` `tests/test_runner.py` — `"멈춘 일정 알림은 알림 시각이 지나도 나오지 않는다"`

### 4-3. Phase 3

#### 화면
26. [x] `[NEW]` `tests/test_cli.py` — `"tick은 출발 알림 다음에 시각이 된 일정 알림을 내용과 알림 시각으로 보이고 매주 알림에는 매주를 붙인다"`
27. [x] `[NEW]` `tests/test_chat.py` — `"chat의 tick은 시각이 된 일정 알림을 보이고 보낼 알림이 하나도 없으면 없다고 알린다"`
28. [x] `[NEW]` `tests/test_cli.py` — `"질문 줄은 그 질문에 누를 수 있는 버튼만 안내한다"`
   - 후보 추가 → `(추가/패스/다시보지않기)`
   - 출발 알림 → `(등록/패스/다시보지않기)`
   - 일정 알림 → `(등록/패스)`

#### 프롬프트
29. [x] `[NEW]` `tests/test_agent.py` — `"시스템 프롬프트는 일정 알림을 묻는 도구와 멈추는 도구를 안내한다"`

### 수동 확인

> Gemini 하루 한도가 남아 있을 때 실제 모드 `chat`에서 확인한다. 시각은 `/now`로 옮긴다.

#### 한 번 알림
- [x] "다음 주 화요일에 체육복 보내야 해"를 보내면 `╭─ 질문 N · 일정 알림` 카드에 `체육복`과 `알림 MM/DD(월) 20:00` 줄이 나온다. 버튼은 [등록] [이번엔 패스]만 있다. 2026-12-17 확인: 카드 제목은 번호 없이 `╭─ 일정 알림`이다(choice-lists에서 바뀜).
- [x] [등록]을 누르고 `/now`로 그 월요일 20:00에 옮겨 `/tick`을 하면 `[일정 알림] 체육복 — MM-DD 20:00`이 나온다. 한 번 더 `/tick`하면 나오지 않는다. 2026-12-17 확인: 알림 문장은 `[일정 알림]` 아래 "내일(12/22 화) 지우 체육복 잊지 마세요."로 바뀌었다.

#### 매주 알림
- [x] "매주 금요일에 낮잠 이불 챙겨"를 보내면 알림 줄 끝에 ` · 매주`가 붙는다. 2026-12-17 확인.
- [x] [등록] 뒤 목요일 20:00과 다음 주 목요일 20:00에 각각 `/tick`하면 `[일정 알림] 낮잠 이불 — MM-DD 20:00 (매주)`가 한 번씩 나온다. 2026-12-17 확인: 두 주 모두 한 번씩 나왔다. 둘째 주 문장의 날짜가 01/01이 아니라 12/25로 나왔다(7-6).
- [x] "이제 낮잠 이불 안 챙겨도 돼"를 보내면 비서가 멈췄다고 답한다. 다음 주 목요일 20:00에 `/tick`하면 나오지 않는다. 2026-12-17 확인.

#### 거절
- [x] 일정 알림 질문에 [이번엔 패스]를 누르면 알림이 나오지 않는다. `/questions`에 질문이 남지 않는다. 2026-12-17 확인.

---

## 5. Prerequisites

- Gemini 하루 요청 한도가 남아 있어야 수동 확인을 할 수 있다.
- 기존 SQLite 파일에는 `CREATE TABLE IF NOT EXISTS`로 `alerts` 테이블이 더해진다. 기존 데이터는 그대로다.

### 배포 전 작업

없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| 일정 알림 | 어린이집·유치원에 보낼 것이나 챙길 것을 알려 주는 알림. 출발 알림과 다른 종류다 | `ApprovalKind.SCHEDULE_ALERT`, `Alert` |
| 보내는 날 | 부모가 말한 준비물을 보내야 하는 날 | `Alert.due_date` |
| 알림 시각 | 알림이 화면에 나오는 시각. 기본은 보내는 날 전날 20:00 | `Alert.notify_at`, `alert_time()` |
| 알림 키 | 공백을 뺀 내용과 보내는 날짜를 이은 값. 승인과 중복 검사에 쓴다 | `alert_key()` |
| 멈춤 | 부모 요청으로 더는 나오지 않는 알림 상태 | `AlertStatus.STOPPED` |

---

## 7. Backlog

- 7-1. 알림장 문장에서 준비물 목록을 만들고 일정 알림을 제안한다(T12b) — 출처: Scope Out, Dec-1
- 7-2. 텔레그램으로 일정 알림을 보낸다(T8 이후) — 출처: Scope Out, Dec-2
- 7-3. 출발 알림을 거절하면 장소 거절로 기록되는 동작이 맞는지 정한다 — 출처: 함정 2
- 7-4. 출발 알림 승인으로 `schedule_departure`가 두 번 실행되면 출발 알림이 두 개 저장된다 — 출처: 함정 4
- 7-5. "등록된 알림 뭐 있어?"에 답하는 알림 목록 도구 — 출처: Scope Out
- 7-6. 매주 알림이 두 번째 주부터 지난 날짜를 보인다. 보낸 뒤 `notify_at`만 한 주 미루고 `due_date`는 그대로라, `chat.py`의 알림 문장이 첫 주 날짜(12/25)를 쓴다. 2026-12-17 확인: 12/31 20:00 알림이 "12/25(금) 지우 낮잠 이불 잊지 마세요."였다 — 출처: 2026-12-17 수동 확인. 해결: `2026-12-17-weekly-alert-date`
