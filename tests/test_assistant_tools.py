import json
import shutil
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from airang.assistant.tools import TIME_FORMAT_ERROR, AssistantDeps, ToolLog, build_tools
from airang.config import Settings
from airang.domain import KST, ApprovalRequest, Child, FamilyProfile, Schedule
from airang.store import Store
from airang.tools.crowd import load_places
from airang.tools.recorder import Recorder

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=KST)
POI009 = Path(__file__).parent / "fixtures" / "seoul" / "POI009.json"
PROFILE = FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True)


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _tools(tmp_path, mode="replay", handler=None, settings=None, now=NOW):
    handler = handler or (lambda request: httpx.Response(500))
    recorder = Recorder(mode, httpx.Client(transport=httpx.MockTransport(handler)), root=tmp_path)
    deps = AssistantDeps(store=Store(tmp_path / "test.db"), recorder=recorder,
                         settings=settings or Settings(seoul_api_key="test-key"), places=tuple(load_places()))
    log = ToolLog()
    tools = {it.name: it for it in build_tools(deps, now, log)}
    return tools, deps.store, log


def _added(store, name, change=None):
    candidate = store.propose(name, "블로그")
    approval = ApprovalRequest.for_candidate(name, NOW, Schedule())
    approval.approve(NOW)
    candidate.add(approval)
    if change is not None:
        change(candidate)
    store.save_candidate(candidate)


def test_비서는_읽기_도구_6개를_쓴다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    names = set(tools)

    assert names == {"get_family_profile", "list_memories", "list_candidates",
                     "check_crowd", "check_weather", "search_blog_posts"}


def test_혼잡도_도구는_서울_시각_문자열을_받아_예측_결과를_돌려주고_기록기에_쌓는다(tmp_path):
    (tmp_path / "seoul").mkdir()
    shutil.copy(POI009, tmp_path / "seoul" / "POI009.json")
    tools, _, log = _tools(tmp_path)

    result = tools["check_crowd"].invoke({"place_name": "광화문·덕수궁", "arrival": "2026-12-10 11:00"})

    assert "예측" in result
    assert "약간 붐빔" in result
    assert len(log.crowd) == 1


def test_도착_시각_형식이_틀리면_외부_API를_부르지_않고_형식_오류를_돌려준다(tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(500)

    tools, _, log = _tools(tmp_path, mode="real", handler=handler)

    result = tools["check_crowd"].invoke({"place_name": "광화문·덕수궁", "arrival": "2026-12-10T11:00"})

    assert result == TIME_FORMAT_ERROR
    assert requests == []
    assert log.crowd == []


def test_날씨_도구는_서울_시각_문자열을_받아_결과를_돌려주고_기록기에_쌓는다(tmp_path):
    (tmp_path / "weather").mkdir()
    (tmp_path / "weather" / "37.54_127.04.json").write_text(json.dumps({"hourly": {
        "time": ["2026-12-10T10:00", "2026-12-10T11:00"],
        "temperature_2m": [1.5, 3.2],
        "precipitation_probability": [10, 20],
        "precipitation": [0.0, 0.1],
    }}), encoding="utf-8")
    tools, _, log = _tools(tmp_path)

    result = json.loads(tools["check_weather"].invoke(
        {"latitude": 37.54, "longitude": 127.04, "arrival": "2026-12-10 11:00"}))

    assert result["temperature"] == 3.2
    assert result["precipitation_probability"] == 20
    assert len(log.weather) == 1


def test_프로필_도구는_지금_기준_아이_나이와_사는_곳을_돌려준다(tmp_path):
    tools, store, _ = _tools(tmp_path, now=datetime(2030, 1, 1, 8, 0, tzinfo=KST))
    store.save_profile(PROFILE)

    result = tools["get_family_profile"].invoke({})

    assert "8세 7개월" in result
    assert "성남시 분당구" in result


def test_프로필이_없으면_프로필_도구는_프로필_없음을_돌려준다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    result = tools["get_family_profile"].invoke({})

    assert result == "프로필 없음"


def test_후보_도구는_지금_추천할_수_있는_후보만_돌려준다(tmp_path):
    tools, store, _ = _tools(tmp_path)
    _added(store, "서울숲")
    _added(store, "어린이대공원", lambda it: it.never_again())

    result = json.loads(tools["list_candidates"].invoke({}))

    assert [it["이름"] for it in result] == ["서울숲"]


def test_기억_도구는_부모가_말해_둔_조건을_모두_돌려준다(tmp_path):
    tools, store, _ = _tools(tmp_path)
    store.add_memory("주말 오전만 가능", NOW)
    store.add_memory("실내 선호", NOW)

    result = json.loads(tools["list_memories"].invoke({}))

    assert result == ["주말 오전만 가능", "실내 선호"]


def test_블로그_도구는_최신순을_고르면_날짜순으로_검색하고_기록기에_쌓는다(tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"items": [
            {"title": "판교 키즈카페 후기", "description": "아이가 좋아해요", "link": "https://blog.example/1",
             "postdate": "20261201"}]})

    settings = Settings(seoul_api_key="test-key", naver_client_id="test-id", naver_client_secret="test-secret")
    tools, _, log = _tools(tmp_path, mode="real", handler=handler, settings=settings)

    tools["search_blog_posts"].invoke({"query": "판교 키즈카페", "latest": True})

    assert requests[0].url.params["sort"] == "date"
    assert len(log.blog) == 1
