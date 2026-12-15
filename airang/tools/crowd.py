import csv
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

import httpx

from airang.config import MissingKeyError, Settings
from airang.domain import KST, normalize_place_name, require_kst
from airang.tools.recorder import Recorder, ReplayMissingError

SEOUL_URL = "http://openapi.seoul.go.kr:8088/{key}/json/citydata_ppltn/1/5/{name}"
MAX_SIMILAR = 5
# 서울시가 키 없이 열어 둔 sample 키는 광화문·덕수궁만 조회된다
SAMPLE_KEY = "sample"
SAMPLE_PLACE_CODE = "POI009"


@dataclass(frozen=True)
class Place:
    code: str
    name: str


class CrowdStatus(StrEnum):
    FORECAST = "예측"
    CURRENT_NO_FORECAST = "현재 값(예측 없음)"
    CURRENT_BEFORE_FORECAST = "현재 값(예측 시작 전)"
    NOT_COVERED = "혼잡도 정보 없음"
    UNAVAILABLE = "확인 불가"


@dataclass(frozen=True)
class CrowdResult:
    place_name: str
    status: CrowdStatus
    official_name: str | None = None
    level: str | None = None
    basis_time: datetime | None = None
    similar: tuple[str, ...] = ()
    reason: str | None = None


def load_places(path: Path = Path("fixtures/seoul_places.csv")) -> tuple[Place, ...]:
    with path.open(encoding="utf-8") as file:
        return tuple(Place(row["AREA_CD"], row["AREA_NM"]) for row in csv.DictReader(file))


def match_place(name: str, places: tuple[Place, ...]) -> Place | None:
    key = _match_key(name)
    exact = next((it for it in places if _match_key(it.name) == key), None)
    if exact is not None:
        return exact
    overlapping = _overlapping(key, places)
    return overlapping[0] if len(overlapping) == 1 else None


def similar_names(name: str, places: tuple[Place, ...]) -> tuple[str, ...]:
    overlapping = _overlapping(_match_key(name), places)
    return tuple(it.name for it in overlapping[:MAX_SIMILAR])


def get_crowd(place_name: str, arrival: datetime, places: tuple[Place, ...],
              recorder: Recorder, settings: Settings) -> CrowdResult:
    arrival = require_kst(arrival)
    place = match_place(place_name, places)
    if place is None:
        return CrowdResult(place_name, CrowdStatus.NOT_COVERED,
                           similar=similar_names(place_name, places))
    try:
        url = None
        if recorder.mode == "real":
            try:
                key = settings.require("seoul_api_key")
            except MissingKeyError:
                if place.code != SAMPLE_PLACE_CODE:
                    raise
                key = SAMPLE_KEY
            url = SEOUL_URL.format(key=key, name=place.name)
        data = recorder.get_json(f"seoul/{place.code}.json", url)
        return _pick(place_name, place, arrival, data)
    except httpx.HTTPError:
        return _unavailable(place_name, place, "서울 API 호출 실패")
    except ReplayMissingError:
        return _unavailable(place_name, place, "저장된 응답 없음")
    except MissingKeyError:
        return _unavailable(place_name, place,
                            "SEOUL_API_KEY 없음 — 키 없이는 광화문·덕수궁만 조회됩니다")
    except (KeyError, ValueError, IndexError):
        return _unavailable(place_name, place, "응답 형식 오류")


def _pick(place_name: str, place: Place, arrival: datetime, data: dict) -> CrowdResult:
    result = data["RESULT"]
    rows = data.get("SeoulRtd.citydata_ppltn") or []
    if result["RESULT.CODE"] != "INFO-000" or not rows:
        return _unavailable(place_name, place, result["RESULT.MESSAGE"])
    row = rows[0]
    current_time = _parse(row["PPLTN_TIME"])
    if row["FCST_YN"] == "N":
        return CrowdResult(place_name, CrowdStatus.CURRENT_NO_FORECAST, place.name,
                           row["AREA_CONGEST_LVL"], current_time)

    hour = arrival.replace(minute=0, second=0, microsecond=0)
    forecasts = [(_parse(it["FCST_TIME"]), it["FCST_CONGEST_LVL"]) for it in row["FCST_PPLTN"]]
    for time, level in forecasts:
        if time == hour:
            return CrowdResult(place_name, CrowdStatus.FORECAST, place.name, level, time)
    # 첫 예측보다 이른 도착은 현재 값을 기준 시각과 함께 쓴다
    if hour < forecasts[0][0]:
        return CrowdResult(place_name, CrowdStatus.CURRENT_BEFORE_FORECAST, place.name,
                           row["AREA_CONGEST_LVL"], current_time)
    return _unavailable(place_name, place, "예측 범위 밖")


def _unavailable(place_name: str, place: Place, reason: str) -> CrowdResult:
    return CrowdResult(place_name, CrowdStatus.UNAVAILABLE, place.name, reason=reason)


def _parse(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=KST)


def _overlapping(key: str, places: tuple[Place, ...]) -> list[Place]:
    return [it for it in places if key in _match_key(it.name) or _match_key(it.name) in key]


def _match_key(name: str) -> str:
    """혼잡도 장소 찾기에서만 쓰는 비교 키 — 띄어쓰기와 가운뎃점을 무시한다."""
    return normalize_place_name(name).replace("·", "")
