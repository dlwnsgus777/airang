import json
from datetime import datetime, timedelta

import httpx
import pytest

from airang.domain import KST
from airang.tools.recorder import Recorder
from airang.tools.weather import WeatherResult, WeatherStatus, get_weather

BUNDANG = (37.40, 127.13)
FIRST_HOUR = datetime(2026, 12, 10, 0, 0)


def make_http(requests, data=None):
    """받은 요청을 requests에 쌓고 data(없으면 빈 본문)를 200으로 돌려주는 클라이언트."""

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={} if data is None else data)

    return httpx.Client(transport=httpx.MockTransport(handler))


def weather_response(latitude, longitude):
    """2026-12-10 00:00부터 7일(168개) 정시 예보. i번째 정시의 기온은 i/10, 강수 확률은 i%101, 강수량은 i/100."""
    hours = range(168)
    return {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": {
            "time": [(FIRST_HOUR + timedelta(hours=it)).strftime("%Y-%m-%dT%H:%M") for it in hours],
            "temperature_2m": [it / 10 for it in hours],
            "precipitation_probability": [it % 101 for it in hours],
            "precipitation": [it / 100 for it in hours],
        },
    }


def replay_recorder(root, latitude, longitude):
    """좌표 기록 파일에 168개 정시 예보를 저장한 재생 모드 기록기."""
    path = root / "weather" / f"{latitude:.2f}_{longitude:.2f}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(weather_response(latitude, longitude)), encoding="utf-8")
    return Recorder("replay", make_http([]), root=root)


def server_error_recorder(root):
    """날씨 API가 500을 돌려주는 실제 모드 기록기."""
    http = httpx.Client(transport=httpx.MockTransport(lambda it: httpx.Response(500)))
    return Recorder("real", http, root=root)


@pytest.mark.parametrize(("arrival", "expected"), [
    (datetime(2026, 12, 10, 11, 30, tzinfo=KST),
     WeatherResult(*BUNDANG, WeatherStatus.FOUND, datetime(2026, 12, 10, 11, 0, tzinfo=KST), 1.1, 11, 0.11)),
    (datetime(2026, 12, 16, 23, 59, tzinfo=KST),
     WeatherResult(*BUNDANG, WeatherStatus.FOUND, datetime(2026, 12, 16, 23, 0, tzinfo=KST), 16.7, 66, 1.67)),
    (datetime(2026, 12, 17, 0, 0, tzinfo=KST),
     WeatherResult(*BUNDANG, WeatherStatus.UNAVAILABLE, reason="예보 범위 밖")),
], ids=["12-10 11:30", "12-16 23:59", "12-17 00:00"])
def test_도착_시각이_속한_정시의_기온_강수_확률_강수량을_돌려준다(tmp_path, arrival, expected):
    recorder = replay_recorder(tmp_path, *BUNDANG)

    result = get_weather(*BUNDANG, arrival, recorder)

    assert result == expected


def test_결과와_요청과_기록_파일에는_소수_둘째_자리로_반올림한_좌표가_들어간다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http(requests, weather_response(37.54, 127.04)), root=tmp_path)

    result = get_weather(37.5446, 127.0374, datetime(2026, 12, 10, 11, 0, tzinfo=KST), recorder)

    assert (result.latitude, result.longitude) == (37.54, 127.04)
    assert [dict(it.url.params) for it in requests] == [{
        "latitude": "37.54",
        "longitude": "127.04",
        "hourly": "temperature_2m,precipitation_probability,precipitation",
        "timezone": "Asia/Seoul",
        "forecast_days": "7",
    }]
    assert (tmp_path / "weather" / "37.54_127.04.json").exists()


def test_확인_불가_결과에도_반올림한_좌표가_들어간다(tmp_path):
    recorder = Recorder("real", make_http([], weather_response(37.54, 127.04)), root=tmp_path)

    result = get_weather(37.5446, 127.0374, datetime(2026, 12, 17, 0, 0, tzinfo=KST), recorder)

    assert result == WeatherResult(37.54, 127.04, WeatherStatus.UNAVAILABLE, reason="예보 범위 밖")


def test_실제_모드로_조회한_결과를_재생_모드에서_같게_돌려준다(tmp_path):
    arrival = datetime(2026, 12, 10, 11, 30, tzinfo=KST)
    real = Recorder("real", make_http([], weather_response(*BUNDANG)), root=tmp_path)
    real_result = get_weather(*BUNDANG, arrival, real)
    replay = Recorder("replay", make_http([]), root=tmp_path)

    replay_result = get_weather(*BUNDANG, arrival, replay)

    assert replay_result == real_result
    assert replay_result.status == WeatherStatus.FOUND


def test_시간대가_없는_도착_시각은_거절한다(tmp_path):
    recorder = replay_recorder(tmp_path, *BUNDANG)

    with pytest.raises(ValueError, match="시간대가 없는 시각"):
        get_weather(*BUNDANG, datetime(2026, 12, 10, 11, 0), recorder)


@pytest.mark.parametrize(("make_recorder", "reason"), [
    (server_error_recorder, "날씨 API 호출 실패"),
    (lambda it: Recorder("replay", make_http([]), root=it), "저장된 응답 없음"),
    (lambda it: Recorder("real", make_http([], {"latitude": 37.40, "longitude": 127.13}), root=it),
     "응답 형식 오류"),
], ids=["HTTP 500", "재생 파일 없음", "hourly 없음"])
def test_날씨를_받지_못하면_확인_불가와_이유를_돌려준다(tmp_path, make_recorder, reason):
    recorder = make_recorder(tmp_path)

    result = get_weather(*BUNDANG, datetime(2026, 12, 10, 11, 0, tzinfo=KST), recorder)

    assert result == WeatherResult(*BUNDANG, WeatherStatus.UNAVAILABLE, reason=reason)
