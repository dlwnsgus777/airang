import json

import httpx
import pytest

from airang.tools.recorder import Recorder, ReplayMissingError

RECORD = "seoul/POI009.json"
URL = "http://openapi.seoul.go.kr:8088/test-key/json/citydata_ppltn/1/5/광화문·덕수궁"


def make_http(responses, requests):
    """responses를 차례로 돌려주고, 받은 요청을 requests에 쌓는 클라이언트."""
    remaining = list(responses)

    def handler(request):
        requests.append(request)
        status, body = remaining.pop(0)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_실제_모드는_받은_응답_본문을_기록_파일에_저장하고_그대로_돌려준다(tmp_path):
    body = {"AREA_NM": "광화문·덕수궁", "AREA_CONGEST_LVL": "약간 붐빔"}
    recorder = Recorder("real", make_http([(200, body)], []), root=tmp_path)

    result = recorder.get_json(RECORD, URL)

    assert result == body
    saved = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert saved == json.dumps(body, ensure_ascii=False, indent=2)


def test_같은_기록_이름으로_두_번_부르면_파일에는_두_번째_응답이_남는다(tmp_path):
    first = {"AREA_CONGEST_LVL": "여유"}
    second = {"AREA_CONGEST_LVL": "붐빔"}
    recorder = Recorder("real", make_http([(200, first), (200, second)], []), root=tmp_path)

    recorder.get_json(RECORD, URL)
    recorder.get_json(RECORD, URL)

    saved = json.loads((tmp_path / RECORD).read_text(encoding="utf-8"))
    assert saved == second


def test_저장_파일에는_키가_든_요청_URL이_없다(tmp_path):
    recorder = Recorder("real", make_http([(200, {"AREA_NM": "광화문·덕수궁"})], []), root=tmp_path)

    recorder.get_json(RECORD, URL)

    saved = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert URL not in saved
    assert "test-key" not in saved


def test_재생_모드는_HTTP를_부르지_않고_기록_파일_내용을_돌려준다(tmp_path):
    body = {"AREA_NM": "광화문·덕수궁", "AREA_CONGEST_LVL": "약간 붐빔"}
    path = tmp_path / RECORD
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    requests = []
    recorder = Recorder("replay", make_http([], requests), root=tmp_path)

    result = recorder.get_json(RECORD, None)

    assert result == body
    assert requests == []


def test_재생_모드에서_기록_파일이_없으면_재생할_수_없다(tmp_path):
    recorder = Recorder("replay", make_http([], []), root=tmp_path)

    with pytest.raises(ReplayMissingError, match=RECORD):
        recorder.get_json(RECORD, None)


def test_실제_모드에서_응답_상태가_오류면_기록_파일을_남기지_않는다(tmp_path):
    recorder = Recorder("real", make_http([(500, {"error": "server"})], []), root=tmp_path)

    with pytest.raises(httpx.HTTPStatusError):
        recorder.get_json(RECORD, URL)

    assert not (tmp_path / RECORD).exists()


def test_실제_모드의_요청은_10초_timeout을_쓴다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http([(200, {})], requests), root=tmp_path)

    recorder.get_json(RECORD, URL)

    assert requests[0].extensions["timeout"] == {
        "connect": 10, "read": 10, "write": 10, "pool": 10,
    }


def test_실제_모드는_받은_헤더를_요청에_실어_보낸다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http([(200, {})], requests), root=tmp_path)

    recorder.get_json(RECORD, URL, params={"query": "판교"},
                      headers={"X-Naver-Client-Id": "test-id"})

    assert requests[0].headers["X-Naver-Client-Id"] == "test-id"


def test_실제_모드는_받은_헤더를_기록_파일에_남기지_않는다(tmp_path):
    body = {"items": [{"title": "판교 키즈카페"}]}
    recorder = Recorder("real", make_http([(200, body)], []), root=tmp_path)

    recorder.get_json(RECORD, URL, params={"query": "판교"},
                      headers={"X-Naver-Client-Id": "test-id"})

    saved = (tmp_path / RECORD).read_text(encoding="utf-8")
    assert "test-id" not in saved


def test_녹화하지_않는_호출은_응답을_돌려주고_파일을_쓰지_않는다(tmp_path):
    body = {"items": [{"title": "판교 키즈카페"}]}
    requests = []
    recorder = Recorder("real", make_http([(200, body)], requests), root=tmp_path)

    result = recorder.fetch_json(URL, {"query": "판교"}, {"X-NCP-APIGW-API-KEY-ID": "test-id"})

    assert result == body
    assert requests[0].headers["X-NCP-APIGW-API-KEY-ID"] == "test-id"
    assert not any(tmp_path.rglob("*"))


def test_녹화하지_않는_호출은_10초_timeout을_쓴다(tmp_path):
    requests = []
    recorder = Recorder("real", make_http([(200, {})], requests), root=tmp_path)

    recorder.fetch_json(URL, {}, {})

    assert requests[0].extensions["timeout"] == {
        "connect": 10, "read": 10, "write": 10, "pool": 10,
    }


def test_녹화하지_않는_호출은_응답_상태가_오류면_HTTP_오류를_낸다(tmp_path):
    recorder = Recorder("real", make_http([(500, {"error": "server"})], []), root=tmp_path)

    with pytest.raises(httpx.HTTPError):
        recorder.fetch_json(URL, {}, {})


def _write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")


def test_재생_모드에서_저장_파일이_없으면_같은_폴더의_기본_응답을_쓰고_기본_응답도_없으면_저장된_응답이_없다고_알린다(tmp_path):
    default = {"AREA_CONGEST_LVL": "여유"}
    _write(tmp_path / "seoul" / "default.json", default)
    recorder = Recorder("replay", make_http([], []), root=tmp_path)

    result = recorder.get_json(RECORD, None)

    assert result == default
    with pytest.raises(ReplayMissingError, match="저장된 응답이 없습니다: kakao/route.json"):
        recorder.get_json("kakao/route.json", None)


def test_재생_모드에서_저장_파일이_있으면_기본_응답이_있어도_저장_파일을_쓴다(tmp_path):
    saved = {"AREA_CONGEST_LVL": "붐빔"}
    _write(tmp_path / RECORD, saved)
    _write(tmp_path / "seoul" / "default.json", {"AREA_CONGEST_LVL": "여유"})
    recorder = Recorder("replay", make_http([], []), root=tmp_path)

    result = recorder.get_json(RECORD, None)

    assert result == saved
