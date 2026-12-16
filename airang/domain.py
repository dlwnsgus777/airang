from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
SATURDAY = 5
VISIT_BLOCK = timedelta(days=30)
EVENING_BEFORE = time(20, 0)
SAME_MORNING = time(7, 30)
WEEK = timedelta(days=7)
WEEKDAYS = "월화수목금토일"
# 예약 시각이 이만큼 넘게 지나면 그 예약은 돌리지 않는다
RUN_GRACE = timedelta(hours=1)
# 기본 예약 시각. 요일은 월요일=0 (datetime.weekday 기준)
DEFAULT_SEARCH_WEEKDAY = 2  # 수요일
DEFAULT_SEARCH_TIME = time(20, 0)
DEFAULT_RECOMMEND_WEEKDAY = 5  # 토요일
DEFAULT_RECOMMEND_TIME = time(8, 0)
TIME_FORMAT_ERROR = "시각 형식 오류: YYYY-MM-DD HH:MM으로 주세요"


class DomainError(Exception):
    """도메인 규칙을 어기는 요청."""


class InvalidProfileError(DomainError): ...
class NeverAgainError(DomainError): ...
class NotApprovedError(DomainError): ...
class ApprovalExpiredError(DomainError): ...
class ApprovalClosedError(DomainError): ...
class WrongAnswerError(DomainError): ...
class QuestionsPendingError(DomainError): ...
class QuestionNotFoundError(DomainError): ...


def require_kst(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError("시간대가 없는 시각입니다. KST를 붙여 주세요.")
    return moment.astimezone(KST)


def parse_arrival(text: str) -> datetime:
    return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=KST)


def normalize_place_name(name: str) -> str:
    return "".join(name.split())


def alert_time(due_date: date, weekly: bool, alert_at: datetime | None, now: datetime) -> datetime | None:
    now = require_kst(now)
    if alert_at is not None:
        # 부모가 말한 시각이 지났으면 등록하지 않는다
        alert_at = require_kst(alert_at)
        return alert_at if alert_at > now else None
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


def alert_key(text: str, due_date: date) -> str:
    return f"{normalize_place_name(text)}@{due_date.isoformat()}"


@dataclass(frozen=True)
class Age:
    years: int
    months: int


@dataclass(frozen=True)
class Child:
    birth_year: int
    birth_month: int
    name: str = ""

    def age(self, today: date) -> Age:
        total = (today.year - self.birth_year) * 12 + (today.month - self.birth_month)
        return Age(years=total // 12, months=total % 12)


@dataclass(frozen=True)
class FamilyProfile:
    chat_id: int
    children: tuple[Child, ...]
    region: str
    has_car: bool
    preference: str | None = None

    def __post_init__(self):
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
        if candidate <= now:
            candidate += timedelta(days=7)
        return candidate

    def latest_runs(self, now: datetime) -> dict[str, datetime]:
        now = require_kst(now)
        return {"search": _latest_slot(self.search_weekday, self.search_time, now),
                "recommend": _latest_slot(self.recommend_weekday, self.recommend_time, now)}


def _latest_slot(weekday: int, clock: time, now: datetime) -> datetime:
    days_back = (now.weekday() - weekday) % 7
    slot = datetime.combine(now.date() - timedelta(days=days_back), clock, KST)
    return slot - WEEK if slot > now else slot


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
    SCHEDULE_ALERT = "일정 알림"


class ApprovalStatus(StrEnum):
    PENDING = "대기"
    APPROVED = "승인"
    REJECTED = "거절"


class Answer(StrEnum):
    ADD = "추가"
    REGISTER = "등록"
    PASS = "이번엔 패스"
    NEVER = "다시 보지 않기"

    def fits(self, kind: ApprovalKind) -> bool:
        if self == Answer.ADD:
            return kind == ApprovalKind.CANDIDATE_ADD
        if self == Answer.REGISTER:
            return kind in (ApprovalKind.DEPARTURE, ApprovalKind.SCHEDULE_ALERT)
        if self == Answer.NEVER:
            return kind != ApprovalKind.SCHEDULE_ALERT
        return True

    @property
    def approves(self) -> bool:
        return self in (Answer.ADD, Answer.REGISTER)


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

    @classmethod
    def for_alert(cls, text: str, due_date: date, notify_at: datetime, now: datetime) -> "ApprovalRequest":
        return cls(ApprovalKind.SCHEDULE_ALERT, alert_key(text, due_date), require_kst(now), require_kst(notify_at))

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
    source: str  # "부모"(부모가 말한 곳) 또는 "비서"(비서가 고른 곳)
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

    def mark_visited(self, at: datetime) -> None:
        until = require_kst(at) + VISIT_BLOCK
        if self.passed_until is None or self.passed_until < until:
            self.passed_until = until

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
        approval.ensure_approved_for(ApprovalKind.SCHEDULE_ALERT, alert_key(text, due_date))
        return cls(text=text, due_date=due_date, notify_at=approval.expires_at, weekly=weekly,
                   approval_id=approval.id)

    def fire(self, now: datetime) -> None:
        if not self.weekly:
            self.status = AlertStatus.SENT
            return
        while self.notify_at <= now:
            self.notify_at += WEEK

    def stop(self) -> None:
        self.status = AlertStatus.STOPPED


class ReminderStatus(StrEnum):
    SCHEDULED = "예약됨"
    SENT = "보냄"
    CANCELED = "취소됨"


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

    def cancel(self) -> None:
        # 지우지 않고 남겨 취소한 사실을 추적한다. 예약 목록은 "예약됨"만 읽어 울리지 않는다
        self.status = ReminderStatus.CANCELED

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
