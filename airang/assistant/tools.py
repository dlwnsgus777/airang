import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool

from airang.assistant.judgement import Evidence
from airang.config import Settings
from airang.domain import (KST, VISIT_BLOCK, ApprovalKind, FamilyProfile, Reminder, normalize_place_name,
                           weekend_of)
from airang.store import Store
from airang.tools.blog import BlogResult, BlogSort, BlogStatus, search_blog
from airang.tools.crowd import CrowdResult, CrowdStatus, Place, get_crowd
from airang.tools.recorder import Recorder
from airang.tools.weather import WeatherResult, get_weather

TIME_FORMAT_ERROR = "시각 형식 오류: YYYY-MM-DD HH:MM으로 주세요"
APPROVAL_TOOLS = ("propose_candidate", "schedule_departure")
NOT_APPROVED = "승인되지 않은 요청이라 실행하지 않았습니다"
DATE_FORMAT_ERROR = "날짜 형식 오류: YYYY-MM-DD로 주세요"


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

    return [get_family_profile, list_memories, list_candidates, check_crowd, check_weather, search_blog_posts,
            propose_candidate, schedule_departure, save_memory, mark_weekend_busy, mark_visited]


def _with_ages(query: str, profile: FamilyProfile | None, now: datetime) -> str:
    if profile is None:
        return query
    ages = [it.age(now.date()) for it in profile.children]
    words = dict.fromkeys(f"{it.years}살" if it.years else f"{it.months}개월" for it in ages)
    missing = [it for it in words if it not in query.split()]
    return " ".join([query, *missing])
