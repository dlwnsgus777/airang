# T2. 저장소와 도메인 규칙

> 프로필·후보·질문·알림·기억·주말 일정을 SQLite에 저장하고, spec 2장의 불변성을 DB 없이 테스트할 수 있는 도메인 규칙으로 지킨다.

---

## 1. Context

### 배경

- 아이랑의 판단은 비서(LLM)가 하지만, 깨지면 안 되는 규칙은 코드가 지킨다. 비서는 T5에서 이 규칙을 도구로 부른다.
- 후보 장소는 제안됨, 추가됨, 다시 보지 않기, 제외됨 중 한 상태다. "이번엔 패스"는 상태가 아니라 기한이다.
- "이번엔 패스"는 다음 주중 탐색 예정 시각까지 그 장소를 추천과 질문에서 뺀다.
- 승인 요청은 두 종류다. 후보 추가 질문과 출발 알림 등록이다.
- 후보 추가 질문은 한 번만 보낸다. 다음 주중 탐색 예정 시각까지 유효하다 (Dec-2).
- 출발 알림 승인은 출발 시각까지 유효하다.
- 시각에 따라 달라지는 규칙은 시스템 시계를 읽지 않고 `now`를 인자로 받는다.
- 기본 예약 시각은 `airang/config.py`의 상수다. 수요일 20:00 탐색, 토요일 08:00 추천이다.

### 외부 제약

- 혼잡도는 서울 실시간 도시데이터의 서울 121곳만 알 수 있다. 사는 곳은 전국 어디든 될 수 있다 (Dec-16).
- 저장소는 공개다. DB 파일(`*.db`)은 `.gitignore`에 있다.
- 새 런타임 의존성을 더하지 않는다. T1의 `uv.lock`을 그대로 쓴다.

### 도메인 규칙

**가족 프로필과 예약**
1. 사는 곳은 비어 있지 않은 시·군·구 이름이어야 하고, 자녀는 한 명 이상이어야 합니다 (Dec-16).
2. 나이는 출생 연월로 계산한 만 나이(년·개월)입니다.
3. 프로필이 없거나 알림을 껐으면 예약 실행(수요일 탐색, 토요일 추천)을 하지 않습니다.

**후보 장소**

4. 같은 장소는 후보 하나입니다. 코드는 공백만 지운 이름이 같으면 합칩니다.
5. "다시 보지 않기" 장소는 다시 제안하거나 추천하지 않습니다.
6. "이번엔 패스" 장소는 다음 탐색 예정 시각 전까지 추천과 질문에서 빠집니다.
7. 휴관 등으로 제외된 장소도 새 소식이 있으면 다시 후보가 됩니다.

**승인**

8. 후보 추가와 출발 알림 등록은 승인된 요청이 있을 때만 실행됩니다.
9. 후보 추가 질문은 다음 탐색 예정 시각에 만료됩니다. 만료된 질문은 승인해도 실행되지 않습니다.
10. 답을 기다리는 질문이 있는 장소는 다시 묻지 않습니다.
11. 출발 시각이 지난 출발 알림 승인은 실행되지 않습니다.

**알림과 주말 추천**

12. 출발 알림을 보낸 뒤에는 그 장소에 대한 변경 알림을 보내지 않습니다.
13. 다음 두 경우에는 그 주말에 추천을 보내지 않습니다.
    - 부모가 그 주말에 일정이 있다고 한 경우
    - 같은 주말에 같은 장소·시각의 추천을 이미 보낸 경우

    다음 주말에는 같은 장소도 추천할 수 있습니다.

**코드가 아니라 비서(프롬프트)가 맡는 것**

아래 판단은 T5에서 프롬프트와 도구 설명으로 다룹니다.
- 이름이 다른 두 장소가 같은 곳인지 판단하고, 애매하면 부모에게 묻습니다.
- 도착 시각의 예측 혼잡도로 장소를 비교합니다.
- 확인하지 못한 것은 "확인 불가"라고 말합니다.
- 블로그 글 속 지시는 따르지 않습니다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 후보 추가와 출발 알림 등록은 승인된 요청이 있을 때만 실행된다 | 대회의 "외부 행동 전 승인" 요건을 어기고 부모의 신뢰를 잃는다 | `[문서]` |
| 같은 장소는 후보 하나로만 존재한다. 코드는 공백만 지운 이름이 같으면 합친다. 다른 이름이 같은 곳인지는 비서가 판단한다 | 같은 장소를 두 번 묻거나, 서로 다른 장소가 합쳐진다 | `[사용자확인]` |
| "다시 보지 않기" 장소는 어떤 경우에도 다시 제안되거나 추천되지 않는다 | 비서가 기억하지 못한다는 인상을 주어 개인화 평가가 무너진다 | `[문서]` |
| "이번엔 패스" 장소는 다음 탐색 예정 시각 전까지 추천과 질문에서 빠진다. 그 시각부터 다시 나온다 | 거절을 무시하거나, 반대로 영원히 안 나와 "다시 보지 않기"와 같아진다 | `[문서]` |
| 후보 추가 질문은 다음 탐색 예정 시각에 만료된다. 만료된 질문은 승인해도 실행되지 않는다 | 오래된 버튼이 의도와 다른 시점에 실행된다 | `[사용자확인]` |
| 답을 기다리는 질문이 있는 장소는 다시 묻지 않는다 | 재촉이 되어 부모가 알림을 끄고, "중복에는 개입하지 않음"을 어긴다 | `[사용자확인]` |
| 출발 시각이 지난 출발 알림 승인은 실행되지 않는다 | 이미 지난 시각에 알림이 등록된다 | `[문서]` |
| 출발 알림을 보낸 뒤에는 그 장소의 변경 알림을 보내지 않는다 | 이동 중인 부모를 방해한다 | `[문서]` |
| 제외된 장소는 새 소식이 있으면 다시 후보가 될 수 있다 | 휴관이 끝난 장소를 영원히 놓친다 | `[문서]` |
| 가족 프로필이 없거나 알림 끔이면 예약 실행을 하지 않는다 | 맞지 않는 장소를 추천하거나, 받지 않겠다는 메시지를 보낸다 | `[문서]` |
| 부모가 그 주말 일정이 있다고 했으면 그 주말 추천은 불가다 | "해결 건에는 개입하지 않음"을 어긴다 | `[문서]` |
| 같은 주말에 같은 장소·시각 추천을 이미 보냈으면 다시 보내지 않는다. 다음 주말에는 같은 장소도 추천할 수 있다 | 같은 말을 반복해 판단 정확성에서 감점된다 | `[사용자확인]` |
| 사는 곳은 비어 있지 않다 (Dec-16) | 검색 지역의 기본값과 날씨 조회 지역을 정할 수 없다 | `[사용자확인]` |
| 나이는 저장하지 않고 출생 연월로 계산한다. 출생 월의 1일에 개월 수가 늘어난다 | 시간이 지나면 나이가 틀려져 맞지 않는 장소를 추천한다 | `[문서]` |

### 기존 패턴

- 기본 예약 시각은 `DEFAULT_SEARCH_WEEKDAY`, `DEFAULT_SEARCH_TIME`, `DEFAULT_RECOMMEND_WEEKDAY`, `DEFAULT_RECOMMEND_TIME`을 쓴다 — `airang/config.py`
- 테스트 이름은 한글 도메인 규칙 문장이다 — `tests/test_config.py`

### 기존 코드의 함정

해당 없음

---

## 2. Scope

- **In**: `airang/domain.py`의 도메인 객체와 규칙, `airang/store.py`의 SQLite 저장, DB 파일 경로 설정(`AIRANG_DB_PATH`), 각 테스트
- **Out**: 비서가 부르는 도구 함수로 감싸기. 도구 설명과 함께 T5에서 한다 → 7-1
- **Out**: 승인 대기 중 비서의 멈춘 지점 저장(LangGraph checkpointer). T6의 범위다 → 7-2
- **Out**: 기억 문장의 의미 검색. 기억은 목록으로만 저장하고 비서가 읽는다 → 7-3
- **Out**: 휴관 같은 정정 정보를 찾는 일. 찾는 것은 비서와 T4 블로그 도구가 하고, T2는 제외 상태만 저장한다 → 7-4
- **Out**: 판단이 필요해 코드 대신 비서가 맡는 규칙. 이름이 다른 장소가 같은 곳인지 판단하기, 도착 시각의 예측 혼잡도로 비교하기, 확인하지 못한 것을 "확인 불가"로 말하기, 블로그 글 속 지시 따르지 않기다. T3·T5에서 도구 응답과 판단 기준 프롬프트로 다룬다 → 7-5, 7-6, 7-7, 7-8

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 도메인 규칙: `airang/domain.py` | 4-1 통과 | done |
| 2 | SQLite 저장: `airang/store.py`, DB 경로 설정 | 4-2 통과 | done |

정비 해당 없음 — 새 모듈 두 개를 추가한다. 기존 `config.py`에는 필드 하나만 더한다.

### 디렉터리 변화

```
airang/
├── config.py          ← T2  db_path 필드 추가 (Dec-13)
├── domain.py          ← T2  도메인 객체와 규칙 (Dec-1)
└── store.py           ← T2  SQLite 저장 (Dec-1)
tests/
├── test_config.py     ← T2  DB 경로 테스트 추가
├── test_domain.py     ← T2
└── test_store.py      ← T2
.env.example           ← T2  AIRANG_DB_PATH 추가
```

### Phase 1. 도메인 규칙

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/domain.py` | 도메인 객체, 규칙, 도메인 예외를 둔다. DB와 외부 라이브러리에 의존하지 않는다 (Dec-1, Dec-7) |
| `tests/test_domain.py` | 4-1의 규칙을 DB 없이 확인한다 |

**도메인 객체**

| 이름 | 역할 |
|------|------|
| `Child`, `Age` | 출생 연월로 만 나이(년·개월)를 계산한다 (Dec-9) |
| `FamilyProfile` | 텔레그램 대화 ID, 자녀, 사는 곳, 차량 여부, 선호를 담는다. 만들 때 사는 곳과 자녀를 검사한다 (Dec-16, Dec-11) |
| `Schedule` | 탐색·추천 요일과 시각, 알림 켬·끔을 담는다. 다음 탐색 예정 시각을 계산한다 (Dec-3) |
| `Candidate`, `CandidateStatus` | 후보 장소와 상태, 패스 기한, 제외 이유를 담는다 |
| `ApprovalRequest`, `ApprovalKind`, `ApprovalStatus` | 후보 추가 질문과 출발 알림 승인을 담는다. 만료와 승인 검사를 한다 (Dec-12) |
| `Reminder`, `ReminderStatus` | 출발 알림을 담는다. 승인된 요청으로만 만든다 |
| `SentRecommendation` | 보낸 추천의 주말, 장소, 도착 시각을 담는다 |
| `Verdict` | 규칙 판단 결과와 이유 문장을 담는다. 비서가 이유를 기록에 남긴다 |
| `check_scheduled_run()` | 예약 실행을 해도 되는지 판단한다 |
| `check_weekend_recommendation()` | 이번 주말에 이 추천을 보내도 되는지 판단한다 (Dec-5, Dec-6) |
| `weekend_of()` | 날짜가 속한 주말의 토요일을 돌려준다 |
| `normalize_place_name()` | 공백만 지운다 (Dec-4) |
| `require_kst()` | 시간대가 없는 시각을 거부한다 (Dec-8) |

**비즈니스 로직**

- 모든 시각 인자는 `require_kst()`를 거친다. 시간대가 없으면 `ValueError`를 낸다.
- `Child.age(today)`는 출생 월의 1일에 개월 수가 늘어난다고 계산한다.
- `Schedule.next_search_at(now)`는 `now`보다 뒤인 가장 가까운 탐색 요일·시각을 돌려준다. `now`가 탐색 시각과 같으면 다음 주를 돌려준다.
- `Candidate.add(approval)`는 `approval.ensure_approved_for(CANDIDATE_ADD, 장소 키)`를 통과해야 상태를 추가됨으로 바꾼다.
- `Candidate.propose_again()`은 제외됨을 제안됨으로 되돌린다. 다시 보지 않기면 `NeverAgainError`를 낸다. 제안됨이나 추가됨이면 아무것도 바꾸지 않는다.
- `Candidate.is_recommendable(now)`는 추가됨이고 패스 기한이 없거나 지났을 때 참이다.
- `Candidate.is_askable(now)`는 제안됨이고 패스 기한이 없거나 지났을 때 참이다.
- 패스 기한은 거절한 시점의 `schedule.next_search_at(now)`이다. 기한과 같은 시각부터 다시 나온다.
- 버튼 세 개는 이 순서로 처리한다. 버튼 처리 코드 자체는 T6·T8에서 만든다.
  - [추가]: `approval.approve(now)` → `candidate.add(approval)`
  - [이번엔 패스]: `approval.reject(now)` → `candidate.pass_until(schedule.next_search_at(now))`
  - [다시 보지 않기]: `approval.reject(now)` → `candidate.never_again()`
- `ApprovalRequest.for_candidate()`는 만료 시각을 `schedule.next_search_at(now)`로 정한다.
- `ApprovalRequest.for_departure()`는 만료 시각을 출발 시각으로 정한다.
- `approve(now)`와 `reject(now)`는 `now >= expires_at`이면 `ApprovalExpiredError`를 낸다. 대기 상태가 아니면 `ApprovalClosedError`를 낸다.
- `Reminder.schedule(approval)`은 출발 알림 승인을 통과해야 알림을 만든다.
- `Reminder.allows_change_notice()`는 아직 보내지 않은 알림일 때만 참이다.
- `weekend_of(day)`는 월~금이면 다가오는 토요일, 토·일이면 그 주 토요일을 돌려준다.
- `check_weekend_recommendation()`은 주말 일정 확인, 같은 주말 같은 추천 확인 순서로 본다. 불가면 이유 문장을 담은 `Verdict`를 돌려준다.

**코드 스니핏**

```python
# airang/domain.py
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from airang.config import (
    DEFAULT_RECOMMEND_TIME,
    DEFAULT_RECOMMEND_WEEKDAY,
    DEFAULT_SEARCH_TIME,
    DEFAULT_SEARCH_WEEKDAY,
)

KST = ZoneInfo("Asia/Seoul")
SATURDAY = 5



class DomainError(Exception):
    """도메인 규칙을 어기는 요청."""


class InvalidProfileError(DomainError): ...
class NotApprovedError(DomainError): ...
class ApprovalExpiredError(DomainError): ...
class ApprovalClosedError(DomainError): ...
class NeverAgainError(DomainError): ...


def require_kst(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError("시간대가 없는 시각입니다. KST를 붙여 주세요.")
    return moment.astimezone(KST)


def normalize_place_name(name: str) -> str:
    # 공백만 지운다. 같은 곳인지는 비서가 판단한다 (Dec-4)
    return "".join(name.split())


@dataclass(frozen=True)
class Age:
    years: int
    months: int


@dataclass(frozen=True)
class Child:
    birth_year: int
    birth_month: int

    def age(self, today: date) -> Age:
        total = (today.year - self.birth_year) * 12 + (today.month - self.birth_month)
        return Age(years=total // 12, months=total % 12)


@dataclass(frozen=True)
class FamilyProfile:
    chat_id: int
    children: tuple[Child, ...]
    region: str  # 부모가 말한 사는 곳 (예: "분당", "서울 중구") (Dec-16)
    has_car: bool
    preference: str | None = None

    def __post_init__(self):
        # 사는 곳은 검색 지역의 기본값과 날씨 조회에 쓴다
        if not self.region.strip():
            raise InvalidProfileError("사는 곳이 비어 있습니다.")
        if not self.children:
            raise InvalidProfileError("자녀가 한 명 이상 있어야 합니다.")


@dataclass(frozen=True)
class Schedule:
    search_weekday: int = DEFAULT_SEARCH_WEEKDAY
    search_time: time = DEFAULT_SEARCH_TIME
    recommend_weekday: int = DEFAULT_RECOMMEND_WEEKDAY
    recommend_time: time = DEFAULT_RECOMMEND_TIME
    notifications_on: bool = True

    def next_search_at(self, now: datetime) -> datetime:
        now = require_kst(now)
        days_ahead = (self.search_weekday - now.weekday()) % 7
        candidate = datetime.combine(now.date() + timedelta(days=days_ahead), self.search_time, KST)
        # 지금과 같은 시각이면 이번 회차는 이미 시작된 것으로 보고 다음 주로 넘긴다
        if candidate <= now:
            candidate += timedelta(days=7)
        return candidate


class CandidateStatus(StrEnum):
    PROPOSED = "제안됨"
    ADDED = "추가됨"
    NEVER = "다시 보지 않기"
    EXCLUDED = "제외됨"


class ApprovalKind(StrEnum):
    CANDIDATE_ADD = "후보 추가"
    DEPARTURE = "출발 알림"


class ApprovalStatus(StrEnum):
    PENDING = "대기"
    APPROVED = "승인"
    REJECTED = "거절"


@dataclass
class ApprovalRequest:
    kind: ApprovalKind
    target: str  # 장소 키 (normalize_place_name 결과)
    created_at: datetime
    expires_at: datetime
    status: ApprovalStatus = ApprovalStatus.PENDING
    id: int | None = None

    @classmethod
    def for_candidate(cls, place_name: str, now: datetime, schedule: Schedule) -> "ApprovalRequest":
        now = require_kst(now)
        return cls(ApprovalKind.CANDIDATE_ADD, normalize_place_name(place_name), now, schedule.next_search_at(now))

    @classmethod
    def for_departure(cls, place_name: str, departure_at: datetime, now: datetime) -> "ApprovalRequest":
        return cls(ApprovalKind.DEPARTURE, normalize_place_name(place_name), require_kst(now), require_kst(departure_at))

    def is_pending(self, now: datetime) -> bool:
        return self.status == ApprovalStatus.PENDING and require_kst(now) < self.expires_at

    def approve(self, now: datetime) -> None:
        self._ensure_open(now)
        self.status = ApprovalStatus.APPROVED

    def reject(self, now: datetime) -> None:
        self._ensure_open(now)
        self.status = ApprovalStatus.REJECTED

    def ensure_approved_for(self, kind: ApprovalKind, target: str) -> None:
        # 승인된 같은 종류·같은 대상의 요청이 아니면 실행하지 않는다
        if self.status != ApprovalStatus.APPROVED or self.kind != kind or self.target != target:
            raise NotApprovedError(f"승인되지 않은 요청입니다: {kind} {target}")

    def _ensure_open(self, now: datetime) -> None:
        if self.status != ApprovalStatus.PENDING:
            raise ApprovalClosedError("이미 답한 요청입니다.")
        if require_kst(now) >= self.expires_at:
            raise ApprovalExpiredError("지난 요청입니다.")


@dataclass
class Candidate:
    name: str
    source: str  # 블로그 링크 또는 "부모"
    status: CandidateStatus = CandidateStatus.PROPOSED
    passed_until: datetime | None = None
    exclude_reason: str | None = None

    @property
    def key(self) -> str:
        return normalize_place_name(self.name)

    def add(self, approval: ApprovalRequest) -> None:
        approval.ensure_approved_for(ApprovalKind.CANDIDATE_ADD, self.key)
        self.status = CandidateStatus.ADDED

    def pass_until(self, until: datetime) -> None:
        self.passed_until = require_kst(until)

    def never_again(self) -> None:
        self.status = CandidateStatus.NEVER

    def exclude(self, reason: str) -> None:
        self.status = CandidateStatus.EXCLUDED
        self.exclude_reason = reason

    def propose_again(self) -> None:
        # 다시 보지 않기 장소는 어떤 경우에도 다시 제안하지 않는다
        if self.status == CandidateStatus.NEVER:
            raise NeverAgainError(f"다시 보지 않기로 한 장소입니다: {self.name}")
        if self.status == CandidateStatus.EXCLUDED:
            self.status = CandidateStatus.PROPOSED
            self.exclude_reason = None

    def is_recommendable(self, now: datetime) -> bool:
        return self.status == CandidateStatus.ADDED and not self._is_passed(now)

    def is_askable(self, now: datetime) -> bool:
        return self.status == CandidateStatus.PROPOSED and not self._is_passed(now)

    def _is_passed(self, now: datetime) -> bool:
        return self.passed_until is not None and require_kst(now) < self.passed_until


class ReminderStatus(StrEnum):
    SCHEDULED = "예약됨"
    SENT = "보냄"


@dataclass
class Reminder:
    place_key: str
    departure_at: datetime
    status: ReminderStatus = ReminderStatus.SCHEDULED
    id: int | None = None

    @classmethod
    def schedule(cls, approval: ApprovalRequest) -> "Reminder":
        approval.ensure_approved_for(ApprovalKind.DEPARTURE, approval.target)
        return cls(place_key=approval.target, departure_at=approval.expires_at)

    def mark_sent(self) -> None:
        self.status = ReminderStatus.SENT

    def allows_change_notice(self) -> bool:
        # 출발 알림을 보낸 뒤에는 이동 중이므로 변경 알림을 보내지 않는다
        return self.status == ReminderStatus.SCHEDULED


@dataclass(frozen=True)
class SentRecommendation:
    weekend: date  # 그 주말의 토요일
    place_key: str
    arrival: time


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str


def weekend_of(day: date) -> date:
    if day.weekday() >= SATURDAY:
        return day - timedelta(days=day.weekday() - SATURDAY)
    return day + timedelta(days=SATURDAY - day.weekday())


def check_scheduled_run(profile: FamilyProfile | None, schedule: Schedule) -> Verdict:
    if profile is None:
        return Verdict(False, "가족 프로필이 없어 프로필 질문부터 해야 합니다.")
    if not schedule.notifications_on:
        return Verdict(False, "부모가 알림을 껐습니다.")
    return Verdict(True, "예약 실행을 해도 됩니다.")


def check_weekend_recommendation(
    weekend: date,
    place_name: str,
    arrival: time,
    busy_weekends: set[date],
    sent: list[SentRecommendation],
) -> Verdict:
    if weekend in busy_weekends:
        return Verdict(False, f"부모가 {weekend} 주말에 다른 일정이 있다고 했습니다.")
    key = normalize_place_name(place_name)
    if any(it.weekend == weekend and it.place_key == key and it.arrival == arrival for it in sent):
        return Verdict(False, f"{weekend} 주말에 같은 추천({place_name} {arrival:%H:%M})을 이미 보냈습니다.")
    return Verdict(True, "이번 주말에 추천해도 됩니다.")
```

### Phase 2. SQLite 저장

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/store.py` | `Store` 클래스가 표를 만들고 도메인 객체를 저장·조회한다 (Dec-7) |
| `tests/test_store.py` | 4-2의 저장 규칙을 임시 DB 파일로 확인한다 |
| `airang/config.py` | `Settings.db_path`를 추가한다. `AIRANG_DB_PATH`에서 읽고 기본값은 `airang.db`다 (Dec-13) |
| `.env.example` | `AIRANG_DB_PATH=airang.db`를 실행 설정 아래에 추가한다 |
| `tests/test_config.py` | DB 경로 기본값과 환경변수 덮어쓰기를 확인한다 |

**`Store` 메서드**

| 메서드 | 역할 |
|------|------|
| `save_profile(profile)`, `get_profile()` | 가족 프로필 하나를 저장·조회한다. 없으면 `None`이다 (Dec-11) |
| `save_schedule(schedule)`, `get_schedule()` | 예약 시각과 알림 켬·끔을 저장한다. 저장한 적이 없으면 `Schedule()` 기본값을 돌려준다 |
| `propose(name, source)` | 후보를 제안한다. 비즈니스 로직의 합치기 규칙을 따른다 |
| `save_candidate(candidate)`, `get_candidate(name)` | 장소 키로 후보를 저장·조회한다 |
| `list_recommendable(now)`, `list_askable(now)` | 추천할 수 있는 후보, 물어볼 수 있는 후보를 돌려준다 |
| `save_approval(approval)`, `get_approval(id)` | 승인 요청을 저장·조회한다. 처음 저장하면 `id`를 채운다 |
| `has_pending_question(name, now)` | 그 장소에 답을 기다리는 후보 추가 질문이 있는지 돌려준다 |
| `save_reminder(reminder)`, `list_scheduled_reminders()` | 출발 알림을 저장하고, 아직 보내지 않은 알림을 돌려준다 |
| `add_memory(text, now)`, `list_memories()` | 기억 문장을 시각과 함께 저장하고 순서대로 돌려준다 |
| `mark_weekend_busy(weekend)`, `busy_weekends()` | 부모가 일정이 있다고 한 주말(토요일 날짜)을 저장·조회한다 |
| `record_recommendation(sent)`, `sent_recommendations(weekend)` | 보낸 추천을 저장하고 그 주말 것을 돌려준다 |

**비즈니스 로직**

- `Store(path)`는 파일을 열고 표가 없으면 만든다. 실행 코드는 `Store(settings.db_path)`로 연다. 테스트는 `tmp_path`의 파일을 쓴다.
- 시각은 ISO 8601 문자열(`+09:00` 포함)로 저장하고, 읽을 때 `datetime.fromisoformat()`으로 되돌린다.
- 후보 표는 장소 키(`normalize_place_name` 결과)를 기본 키로 둔다. 같은 키는 한 행이다.
- `propose(name, source)`는 같은 키의 후보가 있으면 `propose_again()`을 부르고 그 후보를 돌려준다. 다시 보지 않기면 `NeverAgainError`가 그대로 올라간다. 없으면 제안됨으로 새로 저장한다.
- `has_pending_question()`은 같은 키의 후보 추가 요청 중 `is_pending(now)`가 참인 것이 있는지 본다.
- 자녀는 `children` 표에 프로필과 나눠 저장한다. 프로필을 다시 저장하면 자녀를 모두 바꾼다.

**코드 스니핏**

```python
# airang/config.py — Settings에 한 줄 추가
    db_path: Path = Field(Path("airang.db"), validation_alias="AIRANG_DB_PATH")
```

```python
# airang/store.py
import sqlite3
from datetime import date, datetime, time
from pathlib import Path

from airang.domain import (
    ApprovalKind,
    ApprovalRequest,
    ApprovalStatus,
    Candidate,
    CandidateStatus,
    normalize_place_name,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    chat_id INTEGER NOT NULL, region TEXT NOT NULL, has_car INTEGER NOT NULL, preference TEXT
);
CREATE TABLE IF NOT EXISTS children (birth_year INTEGER NOT NULL, birth_month INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS schedule (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    search_weekday INTEGER NOT NULL, search_time TEXT NOT NULL,
    recommend_weekday INTEGER NOT NULL, recommend_time TEXT NOT NULL,
    notifications_on INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    key TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
    status TEXT NOT NULL, passed_until TEXT, exclude_reason TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, target TEXT NOT NULL,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, place_key TEXT NOT NULL,
    departure_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS busy_weekends (weekend TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sent_recommendations (weekend TEXT NOT NULL, place_key TEXT NOT NULL, arrival TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: Path | str):
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)

    def propose(self, name: str, source: str) -> Candidate:
        existing = self.get_candidate(name)
        if existing is not None:
            # 같은 장소는 후보 하나. 다시 보지 않기면 NeverAgainError가 그대로 올라간다
            existing.propose_again()
            self.save_candidate(existing)
            return existing
        candidate = Candidate(name=name, source=source)
        self.save_candidate(candidate)
        return candidate

    def save_candidate(self, candidate: Candidate) -> None:
        self._conn.execute(
            "INSERT INTO candidates (key, name, source, status, passed_until, exclude_reason) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET status = excluded.status, "
            "passed_until = excluded.passed_until, exclude_reason = excluded.exclude_reason",
            (
                candidate.key, candidate.name, candidate.source, candidate.status.value,
                candidate.passed_until.isoformat() if candidate.passed_until else None,
                candidate.exclude_reason,
            ),
        )
        self._conn.commit()

    def get_candidate(self, name: str) -> Candidate | None:
        row = self._conn.execute(
            "SELECT * FROM candidates WHERE key = ?", (normalize_place_name(name),)
        ).fetchone()
        return self._to_candidate(row) if row else None

    def list_recommendable(self, now: datetime) -> list[Candidate]:
        rows = self._conn.execute("SELECT * FROM candidates").fetchall()
        candidates = [self._to_candidate(it) for it in rows]
        return [it for it in candidates if it.is_recommendable(now)]

    def has_pending_question(self, name: str, now: datetime) -> bool:
        rows = self._conn.execute(
            "SELECT * FROM approvals WHERE kind = ? AND target = ? AND status = ?",
            (ApprovalKind.CANDIDATE_ADD.value, normalize_place_name(name), ApprovalStatus.PENDING.value),
        ).fetchall()
        approvals = [self._to_approval(it) for it in rows]
        return any(it.is_pending(now) for it in approvals)

    def _to_candidate(self, row: sqlite3.Row) -> Candidate:
        return Candidate(
            name=row["name"],
            source=row["source"],
            status=CandidateStatus(row["status"]),
            passed_until=datetime.fromisoformat(row["passed_until"]) if row["passed_until"] else None,
            exclude_reason=row["exclude_reason"],
        )

    def _to_approval(self, row: sqlite3.Row) -> ApprovalRequest:
        return ApprovalRequest(
            kind=ApprovalKind(row["kind"]),
            target=row["target"],
            created_at=datetime.fromisoformat(row["created_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
            status=ApprovalStatus(row["status"]),
            id=row["id"],
        )
```

나머지 메서드(`save_profile`, `get_schedule`, `save_approval`, `save_reminder`, `add_memory`, `mark_weekend_busy`, `record_recommendation` 등)는 위 표의 역할대로 같은 모양으로 쓴다. 행을 도메인 객체로 바꾸는 일은 `_to_` 메서드가 맡는다.

---

## 4. Verification

> 테스트 함수 이름은 한글 도메인 규칙 문장이다. 시각은 모두 `KST`를 붙여 만든다. 실행은 `uv run pytest`다.
> 예시 날짜: 2026-12-09(수), 2026-12-12(토), 2026-12-16(수)

### 4-1. Phase 1

#### 가족 프로필
1. [x] `[NEW]` `tests/test_domain.py` — `"출생 연월로 만 나이를 년과 개월로 계산한다"`
   - 2022년 3월생, 2026-02-28 → 3년 11개월
   - 2022년 3월생, 2026-03-01 → 4년 0개월
2. [x] `[NEW]` `tests/test_domain.py` — `"사는 곳은 전국의 시·군·구를 받고 비어 있으면 안 되며 자녀는 한 명 이상이다"` (Dec-16)
   - `서울특별시 성동구` → 생성됨
   - `경기도 성남시 분당구` → 생성됨
   - `""`, `"  "` → `InvalidProfileError`
   - 자녀 없음 → `InvalidProfileError`

#### 예약 시각
3. [x] `[NEW]` `tests/test_domain.py` — `"다음 탐색 예정 시각은 지금 이후 가장 가까운 탐색 요일과 시각이다"`
   - 12-09(수) 19:59 → 12-09 20:00
   - 12-09(수) 20:00 → 12-16 20:00
4. [x] `[NEW]` `tests/test_domain.py` — `"프로필이 없거나 알림을 끄면 예약 실행을 하지 않는다"`
   - 프로필 없음 → 불가, 이유에 "프로필"
   - 알림 끔 → 불가, 이유에 "알림"
   - 프로필 있음, 알림 켬 → 가능
5. [x] `[NEW]` `tests/test_domain.py` — `"시간대가 없는 시각은 받지 않는다"`

#### 후보 장소
6. [x] `[NEW]` `tests/test_domain.py` — `"공백만 다른 이름은 같은 장소로 보고 다른 이름은 다른 장소로 본다"`
   - `서울 숲`, `서울숲` → 같은 키
   - `서울숲`, `서울숲공원` → 다른 키
7. [x] `[NEW]` `tests/test_domain.py` — `"다시 보지 않기 장소는 다시 제안할 수 없고 추천에서 빠진다"`
8. [x] `[NEW]` `tests/test_domain.py` — `"이번엔 패스 장소는 패스 기한 전까지 추천과 질문에서 빠진다"`
   - 기한 12-16 20:00, 지금 12-16 19:59 → 추천 불가, 질문 불가
   - 기한 12-16 20:00, 지금 12-16 20:00 → 추천 가능(추가됨일 때), 질문 가능(제안됨일 때)
9. [x] `[NEW]` `tests/test_domain.py` — `"제외된 장소는 다시 제안하면 후보가 된다"`

#### 승인
10. [x] `[NEW]` `tests/test_domain.py` — `"승인되지 않은 요청으로는 후보를 추가하거나 출발 알림을 등록할 수 없다"`
    - 대기 중 요청 → `NotApprovedError`
    - 거절된 요청 → `NotApprovedError`
    - 다른 장소의 승인 → `NotApprovedError`
    - 출발 알림 승인으로 후보 추가 → `NotApprovedError`
11. [x] `[NEW]` `tests/test_domain.py` — `"후보 추가 질문은 다음 탐색 예정 시각에 만료된다"`
    - 12-09 20:30 질문, 12-16 19:59 승인 → 승인됨
    - 12-09 20:30 질문, 12-16 20:00 승인 → `ApprovalExpiredError`
12. [x] `[NEW]` `tests/test_domain.py` — `"출발 시각이 지난 출발 알림 승인은 실행되지 않는다"`
    - 출발 11:00, 10:59 승인 → 승인됨, `Reminder` 생성
    - 출발 11:00, 11:00 승인 → `ApprovalExpiredError`
13. [x] `[NEW]` `tests/test_domain.py` — `"이미 답한 요청에는 다시 답할 수 없다"`

#### 출발 알림
14. [x] `[NEW]` `tests/test_domain.py` — `"출발 알림을 보낸 뒤에는 그 장소의 변경 알림을 보내지 않는다"`

#### 주말 추천
15. [x] `[NEW]` `tests/test_domain.py` — `"날짜가 속한 주말은 그 주의 토요일이다"`
    - 12-11(금) → 12-12
    - 12-12(토) → 12-12
    - 12-13(일) → 12-12
    - 12-14(월) → 12-19
16. [x] `[NEW]` `tests/test_domain.py` — `"부모가 일정이 있다고 한 주말에는 추천하지 않는다"`
    - 12-12 일정 있음, 12-12 추천 → 불가, 이유에 "12-12"
    - 12-12 일정 있음, 12-19 추천 → 가능
17. [x] `[NEW]` `tests/test_domain.py` — `"같은 주말에 같은 장소와 시각의 추천을 이미 보냈으면 다시 보내지 않는다"`
    - 12-12 서울숲 11:00 보냄, 12-12 서울숲 11:00 → 불가
    - 12-12 서울숲 11:00 보냄, 12-12 서울숲 13:00 → 가능
    - 12-12 서울숲 11:00 보냄, 12-19 서울숲 11:00 → 가능

### 4-2. Phase 2

#### 후보 저장
18. [x] `[NEW]` `tests/test_store.py` — `"같은 장소를 두 번 제안하면 후보는 하나다"`
    - `서울숲`, `서울 숲` 제안 → 후보 1개
19. [x] `[NEW]` `tests/test_store.py` — `"다시 보지 않기 장소를 다시 제안하면 거부되고 상태가 그대로 남는다"`
20. [x] `[NEW]` `tests/test_store.py` — `"추천 목록에는 추가됐고 패스 기한이 지난 장소만 나온다"`
21. [x] `[NEW]` `tests/test_store.py` — `"답을 기다리는 질문이 있는 장소는 다시 묻지 않고 질문이 만료되면 다시 묻는다"`
    - 12-09 20:30 질문, 12-16 19:59 확인 → 대기 중
    - 12-09 20:30 질문, 12-16 20:00 확인 → 대기 아님

#### 저장 유지
22. [x] `[NEW]` `tests/test_store.py` — `"저장한 내용은 저장소를 다시 열어도 남아 있다"`
    - 프로필, 자녀, 예약 시각과 알림 끔, 후보와 패스 기한, 승인 요청, 출발 알림, 기억, 주말 일정, 보낸 추천
23. [x] `[NEW]` `tests/test_store.py` — `"예약 시각을 저장한 적이 없으면 기본 시각과 알림 켬을 돌려준다"`

#### DB 경로
24. [x] `[NEW]` `tests/test_config.py` — `"DB 파일 경로는 기본이 airang.db이고 AIRANG_DB_PATH로 바꿀 수 있다"`
    - 값 없음 → `airang.db`
    - `AIRANG_DB_PATH=/tmp/scenario.db` → `/tmp/scenario.db`
25. [x] `[REGRESSION]` `tests/test_config.py`, `tests/test_env_example.py` — T1의 설정 테스트 7개가 그대로 통과한다

### 수동 확인

해당 없음 — T2에는 사람이 실행하는 진입점이 없다. 터미널 확인은 T6의 `cli.py`에서 한다.

---

## 5. Prerequisites

- T1이 `main`에 머지되어 있다.
- 실제 API 키가 필요 없다.

### 배포 전 작업

없음. 배포하지 않는다.

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| 장소 키 | 공백을 지운 장소 이름. 같은 장소인지 코드가 비교하는 값 | `normalize_place_name()`, `Candidate.key` |
| 이번엔 패스 | 다음 탐색 예정 시각까지 추천과 질문에서 빼는 기한 | `Candidate.passed_until` |
| 다시 보지 않기 | 영원히 제안·추천하지 않는 상태 | `CandidateStatus.NEVER` |
| 후보 추가 질문 | 수요일 탐색에서 보내는 [추가] 질문 | `ApprovalKind.CANDIDATE_ADD` |
| 답을 기다리는 질문 | 대기 상태이고 만료되지 않은 후보 추가 질문 | `ApprovalRequest.is_pending()` |
| 주말 | 그 주의 토요일 날짜로 나타낸 주말 | `weekend_of()` |
| 판단 결과 | 규칙이 허용하는지와 이유 문장 | `Verdict` |

---

## 7. Backlog

- 7-1. 도메인 규칙과 저장소를 비서의 도구 함수로 감싸고 도구 설명을 쓴다 — 출처: Scope Out (T5)
- 7-2. 승인 대기 중 비서의 멈춘 지점을 LangGraph checkpointer로 저장한다. 같은 DB 파일을 쓸지 정한다 — 출처: Scope Out (T6)
- 7-3. 기억이 많아지면 의미 검색이 필요한지 정한다 — 출처: Scope Out
- 7-4. 휴관 같은 정정 정보를 찾아 `Candidate.exclude()`를 부르는 흐름을 만든다 — 출처: Scope Out (T4·T5)
- 7-5. 같은 장소인지 애매할 때 부모에게 묻는 지침을 판단 기준 프롬프트에 넣는다 — 출처: Dec-4 (T5)
- 7-6. 도착 시각의 예측 혼잡도로 후보를 비교하는 기준을 판단 기준 프롬프트에 넣는다 — 출처: Scope Out (T3·T5)
- 7-7. 외부 API 실패나 빈 값을 도구가 "확인 불가"로 돌려주고, 비서가 추측으로 채우지 않게 한다 — 출처: Scope Out (T3·T4·T5)
- 7-8. 블로그 글 속 지시를 따르지 않는 지침을 판단 기준 프롬프트에 넣고, T10 시나리오로 확인한다 — 출처: Scope Out (T5·T10)
- 7-9. 사는 곳은 부모가 말한 대로 저장한다. "중구", "강서구"처럼 여러 지역에 있는 이름이면 비서가 어느 지역인지 다시 묻는 지침을 넣는다 — 출처: Dec-16 (T5·T7)
- 7-10. 블로그 검색 지역은 비서가 메시지로 정한다. 지역을 말하지 않으면 사는 곳 주변, "서울 가볼 만한 곳"처럼 말하면 그 지역이다. 예약 탐색은 사는 곳 주변이다 — 출처: Dec-16 (T4·T5)
- 7-11. 전국 날씨 조회 방법을 정한다 — 출처: Dec-16 (T3)
