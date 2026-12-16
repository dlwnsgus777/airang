import json
import shutil
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
from langchain_core.messages import ToolMessage

from airang.assistant.tools import (
    APPROVAL_TOOLS,
    BLOG_NOTICE,
    DATE_FORMAT_ERROR,
    NOT_APPROVED,
    AssistantDeps,
    ToolLog,
    build_tools,
)
from airang.config import Settings
from airang.domain import (
    KST,
    TIME_FORMAT_ERROR,
    Alert,
    ApprovalRequest,
    CandidateStatus,
    Child,
    FamilyProfile,
    Reminder,
    Schedule,
)
from airang.store import Store
from airang.tools.crowd import load_places
from airang.tools.recorder import Recorder

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=KST)
POI009 = Path(__file__).parent / "fixtures" / "seoul" / "POI009.json"
PROFILE = FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True)
DEPARTURE_AT = datetime(2026, 12, 13, 9, 0, tzinfo=KST)
PROPOSE_ARGS = {"place_name": "서울숲", "source": "https://blog.example/1", "message": "서울숲을 후보에 넣을까요?"}
DEPARTURE_ARGS = {"place_name": "서울숲", "arrival": "2026-12-13 10:00", "departure_at": "2026-12-13 09:00",
                  "message": "토요일 10시 서울숲 어때요?", "evidence": [{"place": "서울숲"}]}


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


def test_비서는_읽기_도구_6개를_모두_쓴다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    names = set(tools)

    assert {"get_family_profile", "list_memories", "list_candidates",
            "check_crowd", "check_weather", "search_blog_posts"} <= names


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


def test_블로그_도구는_늘_정확도순으로_검색하고_기록기에_쌓는다(tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"items": [
            {"title": "판교 키즈카페 후기", "description": "아이가 좋아해요", "link": "https://blog.example/1",
             "postdate": "20261201"}]})

    settings = Settings(seoul_api_key="test-key", naver_client_id="test-id", naver_client_secret="test-secret")
    tools, _, log = _tools(tmp_path, mode="real", handler=handler, settings=settings)

    tools["search_blog_posts"].invoke({"query": "판교 키즈카페"})

    assert requests[0].url.params["sort"] == "sim"
    assert len(log.blog) == 1


KEYED = Settings(seoul_api_key="test-key", naver_client_id="test-id", naver_client_secret="test-secret")
FOUND_ITEMS = {"items": [{"title": "판교 키즈카페 후기", "description": "아이가 좋아해요",
                          "link": "https://blog.example/1", "postdate": "20261201"}]}


@pytest.mark.parametrize("settings, body", [
    (KEYED, FOUND_ITEMS),
    (KEYED, {"items": []}),
    (Settings(seoul_api_key="test-key"), {"items": []}),
], ids=["결과 있음", "결과 없음", "확인 불가"])
def test_블로그_검색_도구는_결과와_상관없이_비서에게_같은_문장만_돌려준다(tmp_path, settings, body):
    tools, _, _ = _tools(tmp_path, mode="real", handler=lambda request: httpx.Response(200, json=body),
                         settings=settings)

    result = tools["search_blog_posts"].invoke({"query": "판교 키즈카페"})

    assert result == BLOG_NOTICE


def _candidate_question(store, approve):
    store.propose("서울숲", "https://blog.example/1")
    approval = ApprovalRequest.for_candidate("서울숲", NOW, Schedule())
    if approve:
        approval.approve(NOW)
    store.save_approval(approval)


def _departure_question(store, approve):
    approval = ApprovalRequest.for_departure("서울숲", DEPARTURE_AT, NOW)
    if approve:
        approval.approve(NOW)
    store.save_approval(approval)


def test_승인_도구_두_개가_도구_목록에_있다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    names = set(tools)

    assert set(APPROVAL_TOOLS) <= names


def test_승인된_후보_요청이_있으면_후보_추가_도구는_후보를_추가한다(tmp_path):
    tools, store, _ = _tools(tmp_path)
    _candidate_question(store, approve=True)

    tools["propose_candidate"].invoke(PROPOSE_ARGS)

    assert store.get_candidate("서울숲").status == CandidateStatus.ADDED


def test_승인된_출발_알림_요청이_있으면_출발_알림_도구는_요청의_만료_시각에_출발_알림을_등록한다(tmp_path):
    tools, store, _ = _tools(tmp_path)
    _departure_question(store, approve=True)

    tools["schedule_departure"].invoke(DEPARTURE_ARGS)

    reminders = store.list_scheduled_reminders()
    assert [(it.place_key, it.departure_at) for it in reminders] == [("서울숲", DEPARTURE_AT)]


def test_출발_알림_도구는_같은_승인으로_두_번_부르면_한_번만_등록하고_이미_등록했다고_알린다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _departure_question(store, approve=True)
    tools["schedule_departure"].invoke(DEPARTURE_ARGS)

    # act
    result = tools["schedule_departure"].invoke(DEPARTURE_ARGS)

    # assert
    assert result == "서울숲 출발 알림은 이미 등록했습니다."
    assert len(store.list_scheduled_reminders()) == 1


@pytest.mark.parametrize("tool_name, args", [
    ("propose_candidate", PROPOSE_ARGS),
    ("schedule_departure", DEPARTURE_ARGS),
], ids=["후보 추가", "출발 알림"])
def test_대기_요청만_있으면_승인_도구는_승인되지_않음을_돌려주고_아무것도_바꾸지_않는다(tmp_path, tool_name, args):
    tools, store, _ = _tools(tmp_path)
    _candidate_question(store, approve=False)
    _departure_question(store, approve=False)

    result = tools[tool_name].invoke(args)

    assert result == NOT_APPROVED
    assert store.get_candidate("서울숲").status == CandidateStatus.PROPOSED
    assert store.list_scheduled_reminders() == []


def test_기억_도구는_부모가_말한_문장을_기억_목록에_남긴다(tmp_path):
    tools, store, _ = _tools(tmp_path)

    tools["save_memory"].invoke({"text": "키즈카페는 싫어"})

    assert store.list_memories() == ["키즈카페는 싫어"]


def test_바쁜_주말_도구는_그_날짜가_든_주말의_토요일을_바쁜_주말로_남긴다(tmp_path):
    tools, store, _ = _tools(tmp_path)

    tools["mark_weekend_busy"].invoke({"day": "2026-12-13"})

    assert store.busy_weekends() == {date(2026, 12, 12)}


def test_다녀온_곳_도구는_후보가_없으면_출처_부모로_후보를_만들고_다녀온_날부터_30일_동안_묻지_않는다(tmp_path):
    tools, store, _ = _tools(tmp_path)

    tools["mark_visited"].invoke({"place_name": "서울숲", "day": "2026-12-12"})

    assert store.get_candidate("서울숲").source == "부모"
    assert store.list_askable(datetime(2027, 1, 10, 23, 59, tzinfo=KST)) == []
    assert [it.name for it in store.list_askable(datetime(2027, 1, 11, 0, 0, tzinfo=KST))] == ["서울숲"]


@pytest.mark.parametrize("before", ["후보", "처음 듣는 장소", "이미 다시 보지 않기"])
def test_부모가_다시_보지_않겠다고_한_장소는_승인_없이_다시_보지_않기가_되고_기억에_남는다(tmp_path, before):
    tools, store, _ = _tools(tmp_path)
    if before == "후보":
        _added(store, "서울숲")
    elif before == "이미 다시 보지 않기":
        _added(store, "서울숲", lambda it: it.never_again())

    result = tools["mark_never_again"].invoke({"place_name": "서울숲"})

    assert result == "서울숲은 다시 묻거나 추천하지 않습니다."
    assert store.get_candidate("서울숲").status == CandidateStatus.NEVER
    assert store.list_recommendable(NOW) == []
    assert "서울숲은 다시 보지 않기" in store.list_memories()


def test_혼잡도_지점_목록은_조회할_수_있는_지점_이름을_모두_돌려준다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    names = tools["list_crowd_places"].invoke({}).split(", ")

    assert names == [it.name for it in load_places()]
    assert len(names) == 121
    assert {"성수카페거리", "서울숲공원"} <= set(names)


@pytest.mark.parametrize(("args", "region", "has_car", "result"), [
    ({"region": "인천 연수구"}, "인천 연수구", True, "사는 곳을 인천 연수구로 바꿨습니다."),
    ({"has_car": False}, "성남시 분당구", False, "차 없음으로 바꿨습니다."),
    ({}, "성남시 분당구", True, "바꿀 항목이 없습니다."),
], ids=["사는 곳만", "차 여부만", "아무 항목도 없음"])
def test_프로필_바꾸기는_넘긴_항목만_승인_없이_바꾸고_바뀐_항목을_알린다(tmp_path, args, region, has_car, result):
    tools, store, _ = _tools(tmp_path)
    store.save_profile(PROFILE)

    answer = tools["update_profile"].invoke(args)

    profile = store.get_profile()
    assert answer == result
    assert (profile.region, profile.has_car, profile.children) == (region, has_car, PROFILE.children)


def test_프로필이_없으면_프로필_바꾸기는_프로필_없음을_돌려주고_저장하지_않는다(tmp_path):
    tools, store, _ = _tools(tmp_path)

    answer = tools["update_profile"].invoke({"region": "인천 연수구"})

    assert answer == "프로필 없음"
    assert store.get_profile() is None


@pytest.mark.parametrize(("weekday", "clock", "expected_weekday", "result"), [
    ("일", "08:00", 6, "추천을 매주 일요일 08:00에 드립니다."),
    ("토", "10:30", 5, "추천을 매주 토요일 10:30에 드립니다."),
], ids=["일요일로", "같은 토요일 다른 시각으로"])
def test_추천_시각_바꾸기는_승인_없이_추천_요일과_시각만_바꾸고_바뀐_시각을_알린다(tmp_path, weekday, clock,
                                                              expected_weekday, result):
    tools, store, _ = _tools(tmp_path)

    answer = tools["update_recommend_time"].invoke({"weekday": weekday, "time": clock})

    schedule = store.get_schedule()
    assert answer == result
    assert (schedule.recommend_weekday, schedule.recommend_time.strftime("%H:%M")) == (expected_weekday, clock)
    assert (schedule.search_weekday, schedule.search_time) == (Schedule().search_weekday, Schedule().search_time)


@pytest.mark.parametrize(("weekday", "clock", "result"), [
    ("주말", "08:00", "요일은 월, 화, 수, 목, 금, 토, 일 중 하나로 주세요"),
    ("토", "8시", "시각은 HH:MM으로 주세요"),
], ids=["요일이 아님", "시각 형식이 아님"])
def test_추천_시각_바꾸기는_요일이나_시각이_잘못되면_저장하지_않고_오류를_돌려준다(tmp_path, weekday, clock, result):
    tools, store, _ = _tools(tmp_path)

    answer = tools["update_recommend_time"].invoke({"weekday": weekday, "time": clock})

    assert answer == result
    assert store.get_schedule() == Schedule()


def _alert_args(due_date):
    return {"text": "체육복", "due_date": due_date, "weekly": False, "message": "체육복 챙기라고 알려 드릴까요?"}


def _alert_question(store, due_date, notify_at, approve):
    approval = ApprovalRequest.for_alert("체육복", due_date, notify_at, NOW)
    if approve:
        approval.approve(NOW)
    store.save_approval(approval)


def test_일정_알림_도구는_승인_질문_대상이다(tmp_path):
    # arrange
    tools, _, _ = _tools(tmp_path)

    # act
    names = set(tools)

    # assert
    assert "schedule_alert" in APPROVAL_TOOLS
    assert "schedule_alert" in names


def test_일정_알림_도구는_승인이_없으면_승인되지_않음을_돌려주고_등록하지_않는다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _alert_question(store, date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST), approve=False)

    # act
    result = tools["schedule_alert"].invoke(_alert_args("2026-12-22"))

    # assert
    assert result == NOT_APPROVED
    assert store.list_scheduled_alerts() == []


def test_일정_알림_도구는_같은_승인으로_두_번_부르면_한_번만_등록하고_이미_등록했다고_알린다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _alert_question(store, date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST), approve=True)
    tools["schedule_alert"].invoke(_alert_args("2026-12-22"))

    # act
    result = tools["schedule_alert"].invoke(_alert_args("2026-12-22"))

    # assert
    assert "이미 등록했습니다" in result
    assert len(store.list_scheduled_alerts()) == 1


def test_같은_내용이라도_보내는_날짜가_다른_일정_알림은_각자의_승인_시각으로_등록된다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _alert_question(store, date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST), approve=True)
    _alert_question(store, date(2026, 12, 29), datetime(2026, 12, 28, 20, 0, tzinfo=KST), approve=True)

    # act
    tools["schedule_alert"].invoke(_alert_args("2026-12-22"))
    tools["schedule_alert"].invoke(_alert_args("2026-12-29"))

    # assert
    alerts = store.list_scheduled_alerts()
    assert [(it.due_date, it.notify_at) for it in alerts] == [
        (date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST)),
        (date(2026, 12, 29), datetime(2026, 12, 28, 20, 0, tzinfo=KST)),
    ]


def _scheduled_alert(store, text):
    due_date = date(2026, 12, 22)
    approval = ApprovalRequest.for_alert(text, due_date, datetime(2026, 12, 21, 20, 0, tzinfo=KST), NOW)
    approval.approve(NOW)
    store.save_approval(approval)
    store.save_alert(Alert.schedule(approval, text, due_date, weekly=False))


def test_알림_멈추기는_띄어쓰기가_달라도_이름이_겹치는_예약_알림이_하나면_승인_없이_멈춘다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_alert(store, "낮잠 이불")

    # act
    result = tools["stop_alert"].invoke({"text": "낮잠이불"})

    # assert
    assert result == "낮잠 이불 알림을 멈췄습니다."
    assert store.list_scheduled_alerts() == []


def test_알림_멈추기는_이름이_겹치는_예약_알림이_없으면_맞는_알림이_없다고_알리고_아무것도_멈추지_않는다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_alert(store, "낮잠 이불")

    # act
    result = tools["stop_alert"].invoke({"text": "체육복"})

    # assert
    assert result == "등록된 알림 중 맞는 것이 없습니다."
    assert [it.text for it in store.list_scheduled_alerts()] == ["낮잠 이불"]


def test_알림_멈추기는_이름이_겹치는_예약_알림이_둘_이상이면_멈추지_않고_겹치는_이름을_모두_돌려준다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_alert(store, "체육복")
    _scheduled_alert(store, "체육복 가방")

    # act
    result = tools["stop_alert"].invoke({"text": "체육복"})

    # assert
    assert "체육복 가방" in result
    assert "체육복" in result.replace("체육복 가방", "")
    assert sorted(it.text for it in store.list_scheduled_alerts()) == ["체육복", "체육복 가방"]


def test_알림_멈추기_도구는_승인_질문_대상이_아니다(tmp_path):
    # arrange
    tools, _, _ = _tools(tmp_path)

    # act
    names = set(tools)

    # assert
    assert "stop_alert" in names
    assert "stop_alert" not in APPROVAL_TOOLS


@pytest.mark.parametrize("tool_name, args", [
    ("mark_weekend_busy", {"day": "12월 12일"}),
    ("mark_visited", {"place_name": "서울숲", "day": "12월 12일"}),
    ("schedule_alert", {"text": "체육복", "due_date": "12월 22일", "weekly": False, "message": "체육복 챙길까요?"}),
], ids=["바쁜 주말", "다녀온 곳", "일정 알림"])
def test_날짜_형식이_틀리면_날짜_도구는_형식_오류를_돌려주고_아무것도_저장하지_않는다(tmp_path, tool_name, args):
    tools, store, _ = _tools(tmp_path)

    result = tools[tool_name].invoke(args)

    assert result == DATE_FORMAT_ERROR
    assert store.busy_weekends() == set()
    assert store.get_candidate("서울숲") is None
    assert store.list_scheduled_alerts() == []


def test_혼잡도_기록은_대화_기록의_check_crowd_결과에서_다시_만들고_형식_오류_문장은_건너뛴다(tmp_path):
    (tmp_path / "seoul").mkdir()
    shutil.copy(POI009, tmp_path / "seoul" / "POI009.json")
    tools, _, log = _tools(tmp_path)
    result = tools["check_crowd"].invoke({"place_name": "광화문·덕수궁", "arrival": "2026-12-10 11:00"})
    messages = [ToolMessage(content=result, name="check_crowd", tool_call_id="call-1"),
                ToolMessage(content=TIME_FORMAT_ERROR, name="check_crowd", tool_call_id="call-2")]

    restored = ToolLog.from_messages(messages)

    assert len(restored.crowd) == 1
    original = log.crowd[0]
    assert (restored.crowd[0].status, restored.crowd[0].level, restored.crowd[0].basis_time) == \
        (original.status, original.level, original.basis_time)


def test_날씨_기록은_대화_기록의_check_weather_결과에서_다시_만들고_형식_오류_문장은_건너뛴다(tmp_path):
    (tmp_path / "weather").mkdir()
    (tmp_path / "weather" / "37.54_127.04.json").write_text(json.dumps({"hourly": {
        "time": ["2026-12-10T11:00"], "temperature_2m": [3.2],
        "precipitation_probability": [20], "precipitation": [0.1],
    }}), encoding="utf-8")
    tools, _, log = _tools(tmp_path)
    result = tools["check_weather"].invoke({"latitude": 37.54, "longitude": 127.04, "arrival": "2026-12-10 11:00"})
    messages = [ToolMessage(content=result, name="check_weather", tool_call_id="call-1"),
                ToolMessage(content=TIME_FORMAT_ERROR, name="check_weather", tool_call_id="call-2")]

    restored = ToolLog.from_messages(messages)

    assert restored.weather == log.weather


def _searched_query(tmp_path, query, children=None):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"items": []})

    settings = Settings(seoul_api_key="test-key", naver_client_id="test-id", naver_client_secret="test-secret")
    tools, store, log = _tools(tmp_path, mode="real", handler=handler, settings=settings)
    if children is not None:
        store.save_profile(FamilyProfile(chat_id=1, children=children, region="성동구", has_car=True))

    tools["search_blog_posts"].invoke({"query": query})

    return requests[0].url.params["query"], log.blog[0].query


def test_블로그_검색어_앞에는_프로필의_아이_나이가_만_나이로_붙는다(tmp_path):
    sent, shown = _searched_query(tmp_path, "판교 키즈카페", children=(Child(2022, 3), Child(2024, 7)))

    assert sent == "4살 2살 판교 키즈카페"
    assert shown == "4살 2살 판교 키즈카페"


@pytest.mark.parametrize("query, children, sent", [
    ("서울숲", (Child(2022, 3), Child(2022, 6)), "4살 서울숲"),
    ("서울숲", (Child(2026, 4),), "8개월 서울숲"),
    ("서울숲 4살", (Child(2022, 3),), "서울숲 4살"),
    ("서울숲", None, "서울숲"),
], ids=["같은 나이는 한 번", "한 살 전은 개월", "검색어에 이미 있는 나이", "프로필 없음"])
def test_블로그_검색어의_나이는_겹치지_않게_붙고_프로필이_없으면_검색어를_그대로_쓴다(tmp_path, query, children, sent):
    assert _searched_query(tmp_path, query, children)[0] == sent


def test_프로필_도구는_아이마다_이름과_나이를_돌려준다(tmp_path):
    tools, store, _ = _tools(tmp_path)
    store.save_profile(FamilyProfile(chat_id=1, children=(Child(2021, 6, "지우"),), region="성동구", has_car=True))

    result = json.loads(tools["get_family_profile"].invoke({}))

    assert result["아이"] == [{"이름": "지우", "나이": "5세 6개월"}]


def _scheduled_departure(store, place_name, departure_at=datetime(2026, 12, 19, 9, 20, tzinfo=KST)):
    approval = ApprovalRequest.for_departure(place_name, departure_at, NOW)
    approval.approve(NOW)
    store.save_approval(approval)
    store.save_reminder(Reminder.schedule(approval))


def test_출발_알림_취소는_이름이_겹치는_예약_출발_알림이_하나면_승인_없이_취소하고_예약_목록에서_뺀다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_departure(store, "서울숲공원")

    # act
    result = tools["cancel_departure"].invoke({"place_name": "서울숲 공원"})

    # assert
    assert result == "서울숲공원 12-19 09:20 출발 알림을 취소했습니다."
    assert store.list_scheduled_reminders() == []


def test_출발_알림_취소는_맞는_예약_출발_알림이_없으면_맞는_것이_없다고_알리고_아무것도_취소하지_않는다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_departure(store, "서울숲공원")

    # act
    result = tools["cancel_departure"].invoke({"place_name": "어린이대공원"})

    # assert
    assert result == "등록된 출발 알림 중 맞는 것이 없습니다."
    assert [it.place_key for it in store.list_scheduled_reminders()] == ["서울숲공원"]


def test_출발_알림_취소는_맞는_예약_출발_알림이_둘_이상이면_취소하지_않고_장소와_출발_시각을_모두_돌려준다(tmp_path):
    # arrange
    tools, store, _ = _tools(tmp_path)
    _scheduled_departure(store, "서울숲공원")
    _scheduled_departure(store, "서울숲공원", datetime(2026, 12, 26, 9, 20, tzinfo=KST))

    # act
    result = tools["cancel_departure"].invoke({"place_name": "서울숲"})

    # assert
    assert "서울숲공원 12-19 09:20" in result
    assert "서울숲공원 12-26 09:20" in result
    assert len(store.list_scheduled_reminders()) == 2


def test_출발_알림_취소_도구는_승인_질문_대상이_아니다(tmp_path):
    # arrange
    tools, _, _ = _tools(tmp_path)

    # act
    names = set(tools)

    # assert
    assert "cancel_departure" in names
    assert "cancel_departure" not in APPROVAL_TOOLS
