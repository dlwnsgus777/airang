import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from airang.config import Settings
from airang.domain import KST
from airang.tools.crowd import (
    CrowdResult,
    CrowdStatus,
    Place,
    get_crowd,
    load_places,
    match_place,
    similar_names,
)
from airang.tools.recorder import Recorder

ARRIVAL = datetime(2026, 12, 10, 11, 0, tzinfo=KST)
GWANGHWAMUN = "광화문·덕수궁"
SEOUL_FOREST = "서울숲공원"
SAMPLE = Path("tests/fixtures/seoul/POI009.json")


def respond_http(requests, respond):
    """받은 요청을 requests에 쌓고 respond(request)의 응답을 돌려주거나 예외를 던지는 클라이언트."""

    def handler(request):
        requests.append(request)
        return respond(request)

    return httpx.Client(transport=httpx.MockTransport(handler))


def make_http(requests, data=None):
    """받은 요청을 requests에 쌓고 data(없으면 빈 본문)를 200으로 돌려주는 클라이언트."""
    return respond_http(requests, lambda it: httpx.Response(200, json={} if data is None else data))


def sample_response():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def replay_recorder(root, data):
    """data를 광화문·덕수궁 기록 파일로 저장한 재생 모드 기록기."""
    path = root / "seoul" / "POI009.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return Recorder("replay", make_http([]), root=root)


def test_장소_목록은_서울시_121곳의_코드와_공식_이름을_담는다():
    places = load_places()

    names = {it.code: it.name for it in places}
    assert len(places) == 121
    assert names["POI101"] == "서울숲공원"
    assert names["POI009"] == "광화문·덕수궁"


@pytest.mark.parametrize("name", ["서울숲공원", "서울숲 공원"])
def test_공백만_다른_이름은_공식_장소로_조회한다(name):
    places = load_places()

    place = match_place(name, places)

    assert place == Place("POI101", "서울숲공원")


@pytest.mark.parametrize(("name", "expected"), [
    ("광화문 덕수궁", Place("POI009", "광화문·덕수궁")),
    ("광화문덕수궁", Place("POI009", "광화문·덕수궁")),
    ("창덕궁 종묘", Place("POI012", "창덕궁·종묘")),
])
def test_가운뎃점_대신_띄어_쓰거나_붙여_쓴_이름은_가운뎃점이_든_공식_장소로_조회한다(name, expected):
    place = match_place(name, load_places())

    assert place == expected


@pytest.mark.parametrize("name", ["광화문, 덕수궁", "광화문/덕수궁"])
def test_쉼표나_빗금으로_이어_쓴_이름은_공식_장소로_조회하지_않는다(name):
    place = match_place(name, load_places())

    assert place is None


@pytest.mark.parametrize(("name", "expected"), [
    ("서울숲", Place("POI101", "서울숲공원")),
    ("남산", Place("POI091", "남산공원")),
    ("광화문", None),
])
def test_이름이_겹치는_공식_장소가_하나뿐이면_그_장소로_조회하고_여럿이면_조회하지_않는다(name, expected):
    place = match_place(name, load_places())

    assert place == expected


@pytest.mark.parametrize(("name", "similar"), [
    ("광화문", ("광화문·덕수궁", "광화문광장")),
    ("판교 아쿠아리움", ()),
])
def test_공식_이름과_다른_이름은_혼잡도_정보_없음과_비슷한_공식_이름_후보를_돌려준다(tmp_path, name, similar):
    recorder = Recorder("replay", make_http([]), root=tmp_path)

    result = get_crowd(name, ARRIVAL, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result.status == CrowdStatus.NOT_COVERED
    assert result.similar == similar


@pytest.mark.parametrize("count", [5, 6])
def test_비슷한_공식_이름_후보는_목록_순서대로_최대_5개다(count):
    places = tuple(Place(f"P{it}", f"공원{it}") for it in range(1, count + 1)) + (Place("X", "시장"),)

    similar = similar_names("공원", places)

    assert similar == ("공원1", "공원2", "공원3", "공원4", "공원5")


def test_혼잡도_정보가_없는_장소는_서울_API를_부르지_않는다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http(requests), root=tmp_path)

    result = get_crowd("판교 아쿠아리움", ARRIVAL, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result.status == CrowdStatus.NOT_COVERED
    assert requests == []


@pytest.mark.parametrize(("hour", "minute", "expected"), [
    (10, 59, CrowdResult(GWANGHWAMUN, CrowdStatus.CURRENT_BEFORE_FORECAST, GWANGHWAMUN, "보통",
                         datetime(2026, 12, 10, 9, 35, tzinfo=KST))),
    (11, 0, CrowdResult(GWANGHWAMUN, CrowdStatus.FORECAST, GWANGHWAMUN, "약간 붐빔",
                        datetime(2026, 12, 10, 11, 0, tzinfo=KST))),
    (11, 59, CrowdResult(GWANGHWAMUN, CrowdStatus.FORECAST, GWANGHWAMUN, "약간 붐빔",
                         datetime(2026, 12, 10, 11, 0, tzinfo=KST))),
    (22, 59, CrowdResult(GWANGHWAMUN, CrowdStatus.FORECAST, GWANGHWAMUN, "여유",
                         datetime(2026, 12, 10, 22, 0, tzinfo=KST))),
    (23, 0, CrowdResult(GWANGHWAMUN, CrowdStatus.UNAVAILABLE, GWANGHWAMUN, reason="예측 범위 밖")),
], ids=["10:59", "11:00", "11:59", "22:59", "23:00"])
def test_도착_시각이_속한_정시의_예측_혼잡도를_돌려준다(tmp_path, hour, minute, expected):
    recorder = replay_recorder(tmp_path, sample_response())
    arrival = datetime(2026, 12, 10, hour, minute, tzinfo=KST)

    result = get_crowd(GWANGHWAMUN, arrival, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result == expected


def test_예측이_없는_장소는_현재_혼잡도와_예측_없음을_돌려준다(tmp_path):
    data = sample_response()
    data["SeoulRtd.citydata_ppltn"][0]["FCST_YN"] = "N"
    recorder = replay_recorder(tmp_path, data)

    result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result == CrowdResult(GWANGHWAMUN, CrowdStatus.CURRENT_NO_FORECAST, GWANGHWAMUN, "보통",
                                 datetime(2026, 12, 10, 9, 35, tzinfo=KST))


def test_실제_모드는_키와_공식_이름으로_서울_API를_부른다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http(requests, sample_response()), root=tmp_path)

    get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert [it.url for it in requests] == [
        httpx.URL("http://openapi.seoul.go.kr:8088/test-key/json/citydata_ppltn/1/5/광화문·덕수궁")]


def test_실제_모드로_조회한_결과를_재생_모드에서_키_없이_같게_돌려준다(tmp_path, monkeypatch):
    monkeypatch.delenv("SEOUL_API_KEY", raising=False)
    real = Recorder("real", make_http([], sample_response()), root=tmp_path)
    real_result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), real, Settings(seoul_api_key="test-key"))
    replay = Recorder("replay", make_http([]), root=tmp_path)

    replay_result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), replay, Settings(seoul_api_key=None))

    assert (tmp_path / "seoul" / "POI009.json").exists()
    assert replay_result == real_result
    assert replay_result.status == CrowdStatus.FORECAST


def test_다른_시간대의_도착_시각은_서울_시간의_정시로_고른다(tmp_path):
    recorder = replay_recorder(tmp_path, sample_response())
    arrival = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)

    result = get_crowd(GWANGHWAMUN, arrival, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result.status == CrowdStatus.FORECAST
    assert result.level == "약간 붐빔"
    assert result.basis_time == datetime(2026, 12, 10, 11, 0, tzinfo=KST)


def test_시간대가_없는_도착_시각은_거절한다(tmp_path):
    recorder = replay_recorder(tmp_path, sample_response())

    with pytest.raises(ValueError, match="시간대가 없는 시각"):
        get_crowd(GWANGHWAMUN, datetime(2026, 12, 10, 11, 0), load_places(), recorder,
                  Settings(seoul_api_key="test-key"))


def server_error(request):
    return httpx.Response(500, text=f"서버 오류 {request.url}")


def connect_error(request):
    raise httpx.ConnectError(f"연결 실패 {request.url}", request=request)


def real_with(respond):
    def build(root, requests):
        return Recorder("real", respond_http(requests, respond), root=root), "test-key"
    return build


def replay_missing(root, requests):
    return Recorder("replay", make_http(requests), root=root), "test-key"


def real_without_key(root, requests):
    return Recorder("real", make_http(requests, sample_response()), root=root), None


def replay_with(edit):
    def build(root, requests):
        data = sample_response()
        edit(data)
        return replay_recorder(root, data), "test-key"
    return build


def seoul_error(data):
    data.clear()
    data["RESULT"] = {"RESULT.CODE": "ERROR-500", "RESULT.MESSAGE": "서버 오류입니다. test 관리자에게 문의하세요."}


def row_without_forecast(data):
    del data["SeoulRtd.citydata_ppltn"][0]["FCST_PPLTN"]


def empty_forecast(data):
    data["SeoulRtd.citydata_ppltn"][0]["FCST_PPLTN"] = []


@pytest.mark.parametrize(("build", "reason"), [
    (real_with(server_error), "서울 API 호출 실패"),
    (real_with(connect_error), "서울 API 호출 실패"),
    (replay_missing, "저장된 응답 없음"),
    (replay_with(seoul_error), "서버 오류입니다. test 관리자에게 문의하세요."),
    (replay_with(row_without_forecast), "응답 형식 오류"),
    (replay_with(empty_forecast), "응답 형식 오류"),
], ids=["HTTP 500", "연결 오류", "재생 파일 없음", "결과 코드 ERROR-500", "행 형식 오류", "예측 목록 빔"])
def test_혼잡도를_받지_못하면_확인_불가와_키가_들어가지_않은_정해진_이유를_돌려준다(tmp_path, monkeypatch, build, reason):
    monkeypatch.delenv("SEOUL_API_KEY", raising=False)
    recorder, key = build(tmp_path, [])

    result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), recorder, Settings(seoul_api_key=key))

    assert result == CrowdResult(GWANGHWAMUN, CrowdStatus.UNAVAILABLE, GWANGHWAMUN, reason=reason)
    assert "test-key" not in result.reason


def test_실제_모드에_키가_없으면_광화문·덕수궁은_sample_키로_서울_API를_불러_혼잡도를_돌려준다(tmp_path, monkeypatch):
    monkeypatch.delenv("SEOUL_API_KEY", raising=False)
    requests = []
    recorder, _ = real_without_key(tmp_path, requests)

    result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), recorder, Settings(seoul_api_key=None))

    assert [it.url for it in requests] == [
        httpx.URL("http://openapi.seoul.go.kr:8088/sample/json/citydata_ppltn/1/5/광화문·덕수궁")]
    assert result.status == CrowdStatus.FORECAST


def test_실제_모드에_키가_없으면_광화문·덕수궁이_아닌_곳은_서울_API를_부르지_않는다(tmp_path, monkeypatch):
    monkeypatch.delenv("SEOUL_API_KEY", raising=False)
    requests = []
    recorder, _ = real_without_key(tmp_path, requests)

    get_crowd(SEOUL_FOREST, ARRIVAL, load_places(), recorder, Settings(seoul_api_key=None))

    assert requests == []


def test_키가_없어_조회하지_못한_곳은_광화문·덕수궁만_조회된다는_사유로_확인_불가를_돌려준다(tmp_path, monkeypatch):
    monkeypatch.delenv("SEOUL_API_KEY", raising=False)
    recorder, _ = real_without_key(tmp_path, [])

    result = get_crowd(SEOUL_FOREST, ARRIVAL, load_places(), recorder, Settings(seoul_api_key=None))

    assert result == CrowdResult(SEOUL_FOREST, CrowdStatus.UNAVAILABLE, SEOUL_FOREST,
                                 reason="SEOUL_API_KEY 없음 — 키 없이는 광화문·덕수궁만 조회됩니다")


def test_행이_빈_응답은_확인_불가를_돌려준다(tmp_path):
    data = sample_response()
    data["SeoulRtd.citydata_ppltn"] = []
    recorder = replay_recorder(tmp_path, data)

    result = get_crowd(GWANGHWAMUN, ARRIVAL, load_places(), recorder, Settings(seoul_api_key="test-key"))

    assert result.status == CrowdStatus.UNAVAILABLE
    assert result.official_name == GWANGHWAMUN
