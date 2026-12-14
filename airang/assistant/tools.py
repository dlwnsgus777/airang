import json
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool

from airang.assistant.judgement import Evidence
from airang.config import Settings
from airang.domain import (KST, VISIT_BLOCK, Alert, Answer, ApprovalKind, FamilyProfile, Reminder, alert_key,
                           normalize_place_name, weekend_of)
from airang.store import Store
from airang.tools.blog import BlogResult, BlogSort, BlogStatus, search_blog
from airang.tools.crowd import CrowdResult, CrowdStatus, Place, get_crowd
from airang.tools.recorder import Recorder
from airang.tools.weather import WeatherResult, get_weather

TIME_FORMAT_ERROR = "시각 형식 오류: YYYY-MM-DD HH:MM으로 주세요"
APPROVAL_TOOLS = ("propose_candidate", "schedule_departure", "schedule_alert")
NOT_APPROVED = "승인되지 않은 요청이라 실행하지 않았습니다"
DATE_FORMAT_ERROR = "날짜 형식 오류: YYYY-MM-DD로 주세요"
PROFILE_CHANGED = {
    "region": lambda value: f"사는 곳을 {value}로 바꿨습니다.",
    "has_car": lambda value: f"{'차 있음' if value else '차 없음'}으로 바꿨습니다.",
    "preference": lambda value: f"선호를 {value}로 바꿨습니다.",
}


@dataclass(frozen=True)
class AssistantDeps:
    store: Store
    recorder: Recorder
    settings: Settings
    places: tuple[Place, ...]


@dataclass
class ToolLog:
    crowd: list[CrowdResult] = field(default_factory=list)
    weather: list[WeatherResult] = field(default_factory=list)
    blog: list[BlogResult] = field(default_factory=list)

    @classmethod
    def from_messages(cls, messages) -> "ToolLog":
        log = cls()
        for it in messages:
            if isinstance(it, ToolMessage) and it.name == "check_crowd":
                try:
                    data = json.loads(it.content)
                except json.JSONDecodeError:
                    continue
                basis = data.get("basis_time")
                log.crowd.append(CrowdResult(
                    place_name=data["place_name"], status=CrowdStatus(data["status"]),
                    official_name=data.get("official_name"), level=data.get("level"),
                    basis_time=datetime.fromisoformat(basis) if basis else None,
                    similar=tuple(data.get("similar") or ()), reason=data.get("reason")))
        return log


def parse_arrival(text: str) -> datetime:
    return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=KST)


def _dump(result) -> str:
    return json.dumps(asdict(result), ensure_ascii=False, default=str)


def blog_notice(result: BlogResult) -> str:
    if result.status == BlogStatus.FOUND:
        return (f"블로그 검색결과 {len(result.posts)}개를 부모에게 보여 줬습니다. 비서는 글 내용을 볼 수 없습니다. "
                "부모가 가 보고 싶은 곳을 말하면 후보로 물어보세요.")
    if result.status == BlogStatus.EMPTY:
        return "블로그 검색 결과가 없다고 부모에게 보여 줬습니다."
    return f"블로그 검색 확인 불가: {result.reason}"


def build_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    @tool
    def get_family_profile() -> str:
        """가족 프로필을 돌려준다. 아이 나이, 사는 곳, 차 여부, 선호가 들어 있다. 없으면 '프로필 없음'."""
        profile = deps.store.get_profile()
        if profile is None:
            return "프로필 없음"
        ages = [f"{it.age(now.date()).years}세 {it.age(now.date()).months}개월" for it in profile.children]
        return json.dumps({"아이 나이": ages, "사는 곳": profile.region, "차 있음": profile.has_car,
                           "선호": profile.preference}, ensure_ascii=False)

    @tool
    def list_memories() -> str:
        """부모가 말해 둔 조건과 취향 목록을 돌려준다."""
        return json.dumps(deps.store.list_memories(), ensure_ascii=False)

    @tool
    def list_candidates() -> str:
        """지금 추천할 수 있는 후보 장소의 이름과 출처를 돌려준다. 거절된 장소는 빠져 있다."""
        return json.dumps([{"이름": it.name, "출처": it.source}
                           for it in deps.store.list_recommendable(now)], ensure_ascii=False)

    @tool
    def check_crowd(place_name: str, arrival: str) -> str:
        """서울 실시간 도시데이터 121곳의 도착 시각 예측 혼잡도를 돌려준다.
        place_name은 장소 이름, arrival은 도착 시각 'YYYY-MM-DD HH:MM'(서울 시각)이다.
        121곳이 아니면 '혼잡도 정보 없음'과 비슷한 공식 이름 후보를 돌려준다."""
        try:
            at = parse_arrival(arrival)
        except ValueError:
            return TIME_FORMAT_ERROR
        result = get_crowd(place_name, at, deps.places, deps.recorder, deps.settings)
        log.crowd.append(result)
        return _dump(result)

    @tool
    def check_weather(latitude: float, longitude: float, arrival: str) -> str:
        """위도·경도 위치의 도착 시각 기온, 강수 확률, 강수량을 돌려준다.
        arrival은 'YYYY-MM-DD HH:MM'(서울 시각)이다. 7일 안만 조회된다."""
        try:
            at = parse_arrival(arrival)
        except ValueError:
            return TIME_FORMAT_ERROR
        result = get_weather(latitude, longitude, at, deps.recorder)
        log.weather.append(result)
        return _dump(result)

    @tool
    def search_blog_posts(query: str, latest: bool = False) -> str:
        """네이버 블로그를 검색해 결과를 부모에게 바로 보여 준다. 비서에게는 보여 준 글 수만 돌아온다.
        검색어 뒤에는 프로필의 아이 나이가 자동으로 붙는다.
        latest가 참이면 최신순, 거짓이면 정확도순이다."""
        result = search_blog(_with_ages(query, deps.store.get_profile(), now),
                             BlogSort.LATEST if latest else BlogSort.RELEVANCE, deps.recorder, deps.settings)
        log.blog.append(result)
        return blog_notice(result)

    @tool
    def propose_candidate(place_name: str, source: str, message: str) -> str:
        """장소를 후보에 넣자고 부모에게 묻는다. 부모가 [추가]를 눌러야 추가된다.
        source는 '부모'(부모가 말한 곳) 또는 '비서'(비서가 고른 곳), message는 부모에게 보일 질문 문장이다.
        출처는 코드가 부모 메시지를 보고 다시 정한다."""
        approval = deps.store.find_approved(ApprovalKind.CANDIDATE_ADD, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        candidate = deps.store.get_candidate(place_name)
        candidate.add(approval)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}을 후보에 추가했습니다."

    @tool
    def schedule_departure(place_name: str, arrival: str, departure_at: str, message: str,
                           evidence: list[Evidence]) -> str:
        """장소를 추천하고 출발 알림을 등록하자고 묻는다. 부모가 [등록]을 눌러야 등록된다.
        arrival·departure_at은 'YYYY-MM-DD HH:MM'(서울 시각), message는 부모에게 보일 추천 문장이다."""
        approval = deps.store.find_approved(ApprovalKind.DEPARTURE, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        deps.store.save_reminder(Reminder.schedule(approval))
        return f"{place_name} 출발 알림을 {approval.expires_at:%m-%d %H:%M}에 등록했습니다."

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

    @tool
    def save_memory(text: str) -> str:
        """부모가 말한 조건이나 취향을 한 문장으로 기억에 남긴다."""
        deps.store.add_memory(text, now)
        return "기억했습니다."

    @tool
    def mark_weekend_busy(day: str) -> str:
        """부모가 그 주말에 다른 일정이 있다고 하면 그 날짜 'YYYY-MM-DD'를 남긴다."""
        try:
            weekend = weekend_of(date.fromisoformat(day))
        except ValueError:
            return DATE_FORMAT_ERROR
        deps.store.mark_weekend_busy(weekend)
        return f"{weekend} 주말은 추천하지 않습니다."

    @tool
    def mark_visited(place_name: str, day: str) -> str:
        """부모가 다녀왔다고 한 장소와 날짜 'YYYY-MM-DD'를 남긴다. 30일 동안 추천하지 않는다."""
        try:
            at = datetime.combine(date.fromisoformat(day), time(0, 0), KST)
        except ValueError:
            return DATE_FORMAT_ERROR
        candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
        candidate.mark_visited(at)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}은 {at + VISIT_BLOCK:%Y-%m-%d}까지 추천하지 않습니다."

    @tool
    def mark_never_again(place_name: str) -> str:
        """부모가 다시 보지 않겠다고 한 장소를 남긴다. 그 장소는 다시 묻거나 추천하지 않는다. 승인 없이 바로 남긴다."""
        candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
        candidate.never_again()
        deps.store.save_candidate(candidate)
        deps.store.add_memory(f"{candidate.name}은 {Answer.NEVER}", now)
        return f"{candidate.name}은 다시 묻거나 추천하지 않습니다."

    @tool
    def list_crowd_places() -> str:
        """혼잡도를 조회할 수 있는 서울 실시간 도시데이터 지점 이름을 모두 돌려준다."""
        return ", ".join(it.name for it in deps.places)

    @tool
    def update_profile(region: str = "", has_car: bool | None = None, preference: str = "") -> str:
        """부모가 이사했거나 차가 생기거나 없어졌거나 선호가 바뀌었다고 하면 가족 프로필을 바꾼다.
        승인 없이 바로 바꾼다. 바꿀 항목만 넘긴다."""
        profile = deps.store.get_profile()
        if profile is None:
            return "프로필 없음"
        changes = {}
        if region.strip():
            changes["region"] = region.strip()
        if has_car is not None:
            changes["has_car"] = has_car
        if preference.strip():
            changes["preference"] = preference.strip()
        if not changes:
            return "바꿀 항목이 없습니다."
        deps.store.save_profile(replace(profile, **changes))
        return " ".join(PROFILE_CHANGED[key](value) for key, value in changes.items())

    return [get_family_profile, list_memories, list_candidates, check_crowd, check_weather, search_blog_posts,
            propose_candidate, schedule_departure, schedule_alert, stop_alert, save_memory, mark_weekend_busy,
            mark_visited, mark_never_again, list_crowd_places, update_profile]


def _with_ages(query: str, profile: FamilyProfile | None, now: datetime) -> str:
    if profile is None:
        return query
    ages = [it.age(now.date()) for it in profile.children]
    words = dict.fromkeys(f"{it.years}살" if it.years else f"{it.months}개월" for it in ages)
    missing = [it for it in words if it not in query.split()]
    return " ".join([query, *missing])
