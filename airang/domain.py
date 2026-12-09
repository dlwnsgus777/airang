from dataclasses import dataclass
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

SEOUL_DISTRICTS = frozenset({
    "종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구",
    "도봉구", "노원구", "은평구", "서대문구", "마포구", "양천구", "강서구", "구로구", "금천구",
    "영등포구", "동작구", "관악구", "서초구", "강남구", "송파구", "강동구",
})


class DomainError(Exception):
    """도메인 규칙을 어기는 요청."""


class InvalidProfileError(DomainError): ...
class NeverAgainError(DomainError): ...
class NotApprovedError(DomainError): ...
class ApprovalExpiredError(DomainError): ...
class ApprovalClosedError(DomainError): ...


def require_kst(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError("시간대가 없는 시각입니다. KST를 붙여 주세요.")
    return moment.astimezone(KST)


def normalize_place_name(name: str) -> str:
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
    district: str
    has_car: bool
    preference: str | None = None

    def __post_init__(self):
        # 날씨 지점을 사는 구로 고르므로 서울 25개 구만 받는다
        if self.district not in SEOUL_DISTRICTS:
            raise InvalidProfileError(f"서울의 구가 아닙니다: {self.district}")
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
        if candidate <= now:
            candidate += timedelta(days=7)
        return candidate


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str


def check_scheduled_run(profile: FamilyProfile | None, schedule: Schedule) -> Verdict:
    if profile is None:
        return Verdict(allowed=False, reason="가족 프로필이 없습니다.")
    if not schedule.notifications_on:
        return Verdict(allowed=False, reason="알림이 꺼져 있습니다.")
    return Verdict(allowed=True, reason="")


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
        if self.status == CandidateStatus.NEVER:
            raise NeverAgainError(f"다시 보지 않기로 한 장소입니다: {self.name}")
        self.status = CandidateStatus.ADDED

    def pass_until(self, until: datetime) -> None:
        self.passed_until = require_kst(until)

    def never_again(self) -> None:
        self.status = CandidateStatus.NEVER

    def exclude(self, reason: str) -> None:
        self.status = CandidateStatus.EXCLUDED
        self.exclude_reason = reason

    def propose_again(self) -> None:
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


def weekend_of(day: date) -> date:
    if day.weekday() >= SATURDAY:
        return day - timedelta(days=day.weekday() - SATURDAY)
    return day + timedelta(days=SATURDAY - day.weekday())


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
