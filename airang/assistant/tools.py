import json
from dataclasses import dataclass, field
from datetime import datetime

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool

from airang.config import Settings
from airang.store import Store
from airang.tools.blog import BlogResult, BlogStatus
from airang.tools.crowd import CrowdResult, CrowdStatus, Place
from airang.tools.recorder import Recorder
from airang.tools.weather import WeatherResult, WeatherStatus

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
            if not isinstance(it, ToolMessage) or it.name not in ("check_crowd", "check_weather"):
                continue
            try:
                data = json.loads(it.content)
            except json.JSONDecodeError:
                continue
            if it.name == "check_crowd":
                basis = data.get("basis_time")
                log.crowd.append(CrowdResult(
                    place_name=data["place_name"], status=CrowdStatus(data["status"]),
                    official_name=data.get("official_name"), level=data.get("level"),
                    basis_time=datetime.fromisoformat(basis) if basis else None,
                    similar=tuple(data.get("similar") or ()), reason=data.get("reason")))
            else:
                hour = data.get("hour")
                log.weather.append(WeatherResult(
                    latitude=data["latitude"], longitude=data["longitude"], status=WeatherStatus(data["status"]),
                    hour=datetime.fromisoformat(hour) if hour else None, temperature=data.get("temperature"),
                    precipitation_probability=data.get("precipitation_probability"),
                    precipitation=data.get("precipitation"), reason=data.get("reason")))
        return log


def blog_notice(result: BlogResult) -> str:
    if result.status == BlogStatus.FOUND:
        return (f"블로그 검색결과 {len(result.posts)}개를 부모에게 보여 줬습니다. 비서는 글 내용을 볼 수 없습니다. "
                "부모가 가 보고 싶은 곳을 말하면 후보로 물어보세요.")
    if result.status == BlogStatus.EMPTY:
        return "블로그 검색 결과가 없다고 부모에게 보여 줬습니다."
    return f"블로그 검색 확인 불가: {result.reason}"


TOOL_ORDER = ("get_family_profile", "list_memories", "list_candidates", "check_crowd", "check_weather",
              "search_blog_posts", "propose_candidate", "schedule_departure", "schedule_alert", "stop_alert",
              "save_memory", "mark_weekend_busy", "mark_visited", "mark_never_again", "list_crowd_places",
              "update_profile", "update_recommend_time")


def build_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    # 세 도구 모듈이 이 모듈의 AssistantDeps·ToolLog를 가져다 써서 맨 위에서 가져오면 순환 import가 된다
    from airang.assistant.approval_tools import approval_tools
    from airang.assistant.read_tools import read_tools
    from airang.assistant.record_tools import record_tools

    tools = {it.name: it for it in [*read_tools(deps, now, log), *approval_tools(deps, now, log),
                                    *record_tools(deps, now, log)]}
    # 도구 순서는 모델 입력이라 바꾸면 저장한 재생 응답이 맞지 않는다
    return [tools[it] for it in TOOL_ORDER]
