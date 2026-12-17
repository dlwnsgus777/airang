import json
from dataclasses import asdict
from datetime import datetime

from langchain_core.tools import BaseTool, tool

from airang.assistant.tools import AssistantDeps, ToolLog
from airang.domain import TIME_FORMAT_ERROR, parse_arrival
from airang.tools.crowd import get_crowd
from airang.tools.weather import get_weather


def read_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    @tool
    def get_family_profile() -> str:
        """가족 프로필을 돌려준다. 아이마다 이름과 나이, 사는 곳, 차 여부, 선호가 들어 있다. 없으면 '프로필 없음'."""
        profile = deps.store.get_profile()
        if profile is None:
            return "프로필 없음"
        children = [{"이름": it.name, "나이": f"{it.age(now.date()).years}세 {it.age(now.date()).months}개월"}
                    for it in profile.children]
        return json.dumps({"아이": children, "사는 곳": profile.region, "차 있음": profile.has_car,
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
    def list_crowd_places() -> str:
        """혼잡도를 조회할 수 있는 서울 실시간 도시데이터 지점 이름을 모두 돌려준다."""
        return ", ".join(it.name for it in deps.places)

    return [get_family_profile, list_memories, list_candidates, check_crowd, check_weather, list_crowd_places]


def _dump(result) -> str:
    return json.dumps(asdict(result), ensure_ascii=False, default=str)

