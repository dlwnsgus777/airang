# T3 혼잡도·날씨 도구

> 비서가 장소의 도착 시각 혼잡도와 날씨를 조회하는 읽기 도구를, 실제 모드와 재생 모드로 만든다.

---

## 1. Context

### 배경

- 비서(LLM)는 추천 근거로 도착 시각의 예측 혼잡도와 날씨를 쓴다.
- 혼잡도는 서울 실시간 도시데이터의 121곳만 조회할 수 있다.
- 사는 곳은 전국이므로 날씨는 전국을 조회한다(Dec-1).
- 외부 API는 실제 모드에서 응답을 파일로 저장하고, 재생 모드에서 저장한 파일을 읽는다.
- T3 도구는 결과 dataclass를 돌려주는 보통 함수다. LangChain `@tool`로 감싸는 일은 T5가 한다(Dec-11).
- 도구의 입력(장소 이름, 도착 시각, 좌표)은 비서가 정한다.

### 외부 제약

- 서울 실시간 도시데이터 `citydata_ppltn` 주소는 `http://openapi.seoul.go.kr:8088/{KEY}/json/citydata_ppltn/1/5/{AREA_NM}`이다. 키가 URL 경로에 들어간다.
- 서울 응답은 현재 혼잡도(`AREA_CONGEST_LVL`, 기준 시각 `PPLTN_TIME`)와 정시별 예측 12개(`FCST_PPLTN[].FCST_TIME`, `FCST_CONGEST_LVL`)를 준다. 2026-12-10 09:35 기준 응답의 예측은 11:00부터 22:00까지다.
- 서울 응답의 결과 코드는 `RESULT["RESULT.CODE"]`다. 정상은 `INFO-000`이다.
- 서울 샘플 키 `sample`은 광화문·덕수궁(`POI009`)만, 최대 5행까지 준다.
- Open-Meteo 주소는 `https://api.open-meteo.com/v1/forecast`다. 키가 없다.
- Open-Meteo는 `hourly=temperature_2m,precipitation_probability,precipitation`, `timezone=Asia/Seoul`, `forecast_days=7`로 오늘 00:00부터 7일치 168개 정시 값을 준다.
- Open-Meteo는 비상업 용도로 하루 1만 회까지 무료다. 데이터는 CC-BY 4.0이라 출처를 밝혀야 한다.
- 저장소는 공개 저장소다. 키는 저장 파일, 오류 문장, 실행 기록에 들어가면 안 된다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 혼잡도는 공백을 지운 이름이 121곳의 공식 이름과 같을 때만 조회한다. 다르면 "혼잡도 정보 없음"과 비슷한 공식 이름 후보를 돌려준다 | 다른 장소의 혼잡도가 추천 근거가 된다 | `[사용자확인]` |
| 121곳 밖 장소는 "혼잡도 정보 없음"을 돌려준다 | 없는 혼잡도를 근거로 "한적하다"고 말한다 | `[문서]` |
| 혼잡도는 도착 시각의 예측을 쓴다. 예측이 없는 장소(`FCST_YN`이 `N`)는 현재 값과 "예측 없음"을 돌려준다 | 출발 시각의 혼잡도로 도착 시각을 판단해 붐비는 곳을 추천한다 | `[문서]` |
| 외부 API 호출이 실패했거나 받은 값이 없으면 "확인 불가"와 이유를 돌려준다. 다른 시각의 값으로 채우지 않는다 | 꾸민 결과가 부모의 판단을 틀리게 만든다 | `[문서]` |
| 재생 모드는 키와 네트워크 없이 저장한 응답만으로 실제 모드와 같은 결과를 낸다 | 심사위원이 재현할 수 없다 | `[문서]` |
| 날씨 결과에는 조회에 쓴 좌표가 들어간다 | 비서가 정한 좌표가 틀렸을 때 추적할 수 없다 | `[사용자확인]` |
| 도구가 받는 시각은 시간대가 붙은 값이어야 하고, 서울 시간으로 바꿔 정시를 고른다 | 다른 시간대의 시각으로 다른 정시의 예측을 고른다 | `[문서]` |
| 키는 저장 파일과 "확인 불가" 이유 문장에 들어가지 않는다 | 공개 저장소와 LangSmith 기록에 키가 노출된다 | `[문서]` |

### 기존 패턴

- 이름 비교는 `normalize_place_name()`을 쓴다 — `airang/domain.py`
- 시간대 검사는 `require_kst()`를 쓴다. 시간대가 없으면 `ValueError`를 내고, 있으면 서울 시간으로 바꿔 돌려준다 — `airang/domain.py`
- 상태 값은 `StrEnum`으로 한국어 값을 둔다(`CandidateStatus`처럼) — `airang/domain.py`
- 결과 객체는 `@dataclass(frozen=True)`로 만든다 — `airang/domain.py`
- 키는 `Settings.require("seoul_api_key")`로 꺼낸다. 비어 있으면 `MissingKeyError`가 난다 — `airang/config.py`

### 기존 코드의 함정

#### 함정 1. `Settings(mode="real")`로 만든 설정은 재생 모드로 남는다

**현재 코드**
- `airang/config.py:28` — `mode`는 `validation_alias="AIRANG_MODE"`만 받는다.

**왜 문제인가**: 필드 이름으로 넘긴 값은 무시되어, 실제 모드 테스트가 재생 모드로 돈다.

| 조건 | 현재 결과 | 기대값 |
|------|---------|-------|
| `Settings(mode="real").mode` | `"replay"` ❌ | `"real"` |

**→ 신규는**:
1. `Recorder`는 `Settings`를 받지 않고 `mode` 문자열을 생성자 인자로 받는다.
2. 키가 필요한 테스트는 `Settings(seoul_api_key="test-key")`로 만든다. `seoul_api_key`는 별칭이 없어 이름으로 넘긴 값이 들어간다.

**기존 코드**: 고치지 않는다. 이번 작업이 `Settings.mode`를 쓰지 않는다. [Dec-11]

---

## 2. Scope

- **In**: 응답 저장·재생 `Recorder`, 121곳 목록 파일과 이름 매칭, 혼잡도 조회 `get_crowd()`, 날씨 조회 `get_weather()`, 광화문·덕수궁 서울 응답과 날씨 응답 기록 파일, spec의 Open-Meteo 반영
- **Out**: `@tool` 감싸기와 비서가 읽을 메시지 문장 → 7-1
- **Out**: 121곳 중 아이와 갈 만한 장소의 실제 응답 저장 → 7-2
- **Out**: 시나리오별 기록 파일 폴더 → 7-3
- **Out**: README의 Open-Meteo·서울 열린데이터 출처 표기 → 7-4

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 응답 저장·재생 | 4-1~4-3 통과 | done |
| 2 | 혼잡도 도구 | 4-4~4-10 통과 | done |
| 3 | 날씨 도구 | 4-11~4-14 통과 | done |

정비 해당 없음 — 새 파일 `airang/tools/recorder.py`, `crowd.py`, `weather.py`를 더한다. 기존 코드는 `normalize_place_name()`, `require_kst()`, `Settings.require()`를 부르기만 한다.

### Phase 1. 응답 저장·재생

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/tools/recorder.py` | `Recorder`, `ReplayMissingError`. 실제 모드는 GET 후 응답 본문을 저장하고, 재생 모드는 저장 파일을 읽는다 |
| `tests/test_recorder.py` | `httpx.MockTransport`로 HTTP를 흉내 낸다(Dec-12) |

**비즈니스 로직**

- 기록 파일 경로는 `root / record`다. `root` 기본값은 `fixtures/api`다.
- 실제 모드는 `http.get(url, params=params, timeout=10)`을 부른다(Dec-15).
- 실제 모드는 상태 코드가 2xx가 아니면 `raise_for_status()`의 `httpx.HTTPStatusError`를 그대로 올린다. 파일은 쓰지 않는다.
- 실제 모드는 응답 JSON을 `ensure_ascii=False`, `indent=2`로 저장한다. 같은 이름의 파일은 덮어쓴다(Dec-9).
- 저장하는 것은 응답 본문뿐이다. URL은 저장하지 않는다.
- 재생 모드는 HTTP를 부르지 않는다. 파일이 없으면 `ReplayMissingError`를 낸다.

**코드 스니핏**

```python
from pathlib import Path
from typing import Literal
import json

import httpx

TIMEOUT_SECONDS = 10


class ReplayMissingError(RuntimeError):
    """재생 모드에서 저장된 응답 파일이 없을 때 난다."""


class Recorder:
    def __init__(self, mode: Literal["replay", "real"], http: httpx.Client,
                 root: Path = Path("fixtures/api")):
        self.mode = mode
        self._http = http
        self._root = root

    def get_json(self, record: str, url: str | None, params: dict | None = None) -> dict:
        path = self._root / record
        if self.mode == "replay":
            if not path.exists():
                raise ReplayMissingError(f"저장된 응답이 없습니다: {record}")
            return json.loads(path.read_text(encoding="utf-8"))

        response = self._http.get(url, params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data
```

### Phase 2. 혼잡도 도구

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `fixtures/seoul_places.csv` | 121곳의 `AREA_CD`, `AREA_NM` 두 열. 서울시 장소 목록(OA-21285)에서 만든다(Dec-8) |
| `fixtures/api/seoul/POI009.json` | 샘플 키로 받은 광화문·덕수궁 응답(Dec-4) |
| `airang/tools/crowd.py` | `Place`, `CrowdStatus`, `CrowdResult`, `load_places()`, `match_place()`, `similar_names()`, `get_crowd()` |
| `tests/test_crowd.py` | 이름 매칭, 시각 선택, 실패, 재생 테스트 |

**비즈니스 로직**

- `fixtures/seoul_places.csv`는 내려받은 `list.xlsx`의 `장소목록` 시트에서 `AREA_CD`, `AREA_NM` 열만 옮긴다. 엑셀은 표준 라이브러리 `zipfile`과 `xml`로 읽는다. 새 의존성을 더하지 않는다.
- `get_crowd()` 순서
  1. `require_kst(arrival)`로 시간대를 검사하고 서울 시간으로 바꾼다.
  2. `match_place()`로 공식 장소를 찾는다. 없으면 `NOT_COVERED`와 `similar_names()` 후보를 돌려준다(Dec-3).
  3. 실제 모드면 `settings.require("seoul_api_key")`로 키를 꺼내 URL을 만든다. 재생 모드는 URL 없이 부른다.
  4. `recorder.get_json(f"seoul/{place.code}.json", url)`을 부른다.
  5. 결과 코드가 `INFO-000`이 아니거나 행이 없으면 `UNAVAILABLE`과 응답의 `RESULT.MESSAGE`를 돌려준다.
  6. `FCST_YN`이 `N`이면 `CURRENT_NO_FORECAST`와 현재 값을 돌려준다.
  7. 도착 시각을 정시로 내려 같은 `FCST_TIME` 행을 찾는다. 있으면 `FORECAST`를 돌려준다(Dec-6).
  8. 정시가 첫 예측보다 이르면 `CURRENT_BEFORE_FORECAST`와 현재 값을 `PPLTN_TIME`과 함께 돌려준다.
  9. 정시가 마지막 예측보다 늦으면 `UNAVAILABLE`과 "예측 범위 밖"을 돌려준다.
- 실패 이유 문장은 정해진 문장만 쓴다(Dec-10). `str(exc)`는 쓰지 않는다. httpx 오류 문장에는 키가 든 URL이 들어간다.

| 잡는 예외 | 이유 문장 |
|---------|---------|
| `httpx.HTTPError` | `"서울 API 호출 실패"` |
| `ReplayMissingError` | `"저장된 응답 없음"` |
| `MissingKeyError` | `"SEOUL_API_KEY 없음"` |
| `KeyError`, `ValueError` | `"응답 형식 오류"` |

- `similar_names()`는 공백을 지운 두 이름 중 한쪽이 다른 쪽을 포함하면 후보로 넣는다. 목록 순서대로 최대 5개다(Dec-14).

**코드 스니핏**

```python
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
    key = normalize_place_name(name)
    return next((it for it in places if normalize_place_name(it.name) == key), None)


def similar_names(name: str, places: tuple[Place, ...]) -> tuple[str, ...]:
    key = normalize_place_name(name)
    names = [it.name for it in places
             if key in normalize_place_name(it.name) or normalize_place_name(it.name) in key]
    return tuple(names[:MAX_SIMILAR])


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
            url = SEOUL_URL.format(key=settings.require("seoul_api_key"), name=place.name)
        data = recorder.get_json(f"seoul/{place.code}.json", url)
        return _pick(place_name, place, arrival, data)
    except httpx.HTTPError:
        return _unavailable(place_name, place, "서울 API 호출 실패")
    except ReplayMissingError:
        return _unavailable(place_name, place, "저장된 응답 없음")
    except MissingKeyError:
        return _unavailable(place_name, place, "SEOUL_API_KEY 없음")
    except (KeyError, ValueError):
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
```

### Phase 3. 날씨 도구

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `fixtures/api/weather/37.40_127.13.json` | 실제 모드로 받은 분당 날씨 응답 |
| `airang/tools/weather.py` | `WeatherStatus`, `WeatherResult`, `get_weather()` |
| `tests/test_weather.py` | 정시 선택, 7일 범위, 실패, 재생 테스트 |

**비즈니스 로직**

- 좌표는 소수 둘째 자리로 반올림한다. 반올림한 값으로 요청하고, 기록 파일 이름과 결과에 쓴다(Dec-13).
- 기록 파일 이름은 `weather/{위도:.2f}_{경도:.2f}.json`이다.
- 도착 시각을 정시로 내려 `hourly.time`에서 같은 행을 찾는다. 시각 문자열 형식은 `2026-12-10T11:00`이다.
- 같은 행이 없으면 `UNAVAILABLE`과 "예보 범위 밖"을 돌려준다(Dec-7).
- 실패 이유 문장은 `httpx.HTTPError` → `"날씨 API 호출 실패"`, `ReplayMissingError` → `"저장된 응답 없음"`, `KeyError`·`ValueError` → `"응답 형식 오류"`다.

**코드 스니핏**

```python
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import httpx

from airang.domain import require_kst
from airang.tools.recorder import Recorder, ReplayMissingError

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = "temperature_2m,precipitation_probability,precipitation"


class WeatherStatus(StrEnum):
    FOUND = "확인됨"
    UNAVAILABLE = "확인 불가"


@dataclass(frozen=True)
class WeatherResult:
    latitude: float
    longitude: float
    status: WeatherStatus
    hour: datetime | None = None
    temperature: float | None = None
    precipitation_probability: int | None = None
    precipitation: float | None = None
    reason: str | None = None


def get_weather(latitude: float, longitude: float, arrival: datetime,
                recorder: Recorder) -> WeatherResult:
    arrival = require_kst(arrival)
    lat, lon = round(latitude, 2), round(longitude, 2)
    params = {"latitude": lat, "longitude": lon, "hourly": HOURLY,
              "timezone": "Asia/Seoul", "forecast_days": 7}
    try:
        data = recorder.get_json(f"weather/{lat:.2f}_{lon:.2f}.json", WEATHER_URL, params)
        hourly = data["hourly"]
        hour = arrival.replace(minute=0, second=0, microsecond=0)
        key = hour.strftime("%Y-%m-%dT%H:%M")
        if key not in hourly["time"]:
            return WeatherResult(lat, lon, WeatherStatus.UNAVAILABLE, reason="예보 범위 밖")
        index = hourly["time"].index(key)
        return WeatherResult(lat, lon, WeatherStatus.FOUND, hour,
                             hourly["temperature_2m"][index],
                             hourly["precipitation_probability"][index],
                             hourly["precipitation"][index])
    except httpx.HTTPError:
        return WeatherResult(lat, lon, WeatherStatus.UNAVAILABLE, reason="날씨 API 호출 실패")
    except ReplayMissingError:
        return WeatherResult(lat, lon, WeatherStatus.UNAVAILABLE, reason="저장된 응답 없음")
    except (KeyError, ValueError):
        return WeatherResult(lat, lon, WeatherStatus.UNAVAILABLE, reason="응답 형식 오류")
```

---

## 4. Verification

### 4-1. Phase 1

#### 응답 저장·재생
1. [x] `[NEW]` `tests/test_recorder.py` — `"실제 모드는 받은 응답 본문을 기록 파일에 저장하고 그대로 돌려준다"`
   - 같은 기록 이름으로 두 번 부르면 → 파일에는 두 번째 응답이 남는다
   - 저장 파일에 → 요청 URL 문자열이 없다
2. [x] `[NEW]` `tests/test_recorder.py` — `"재생 모드는 HTTP를 부르지 않고 기록 파일을 읽는다"`
   - 기록 파일이 있으면 → 파일 내용을 돌려주고 MockTransport 호출 횟수는 0이다
   - 기록 파일이 없으면 → `ReplayMissingError`
3. [x] `[NEW]` `tests/test_recorder.py` — `"실제 모드에서 응답 상태가 오류면 기록 파일을 남기지 않는다"`
   - 상태 200 → 저장한다
   - 상태 500 → `httpx.HTTPStatusError`, 파일이 없다

### 4-2. Phase 2

#### 장소 목록
4. [x] `[NEW]` `tests/test_crowd.py` — `"장소 목록은 서울시 121곳의 코드와 공식 이름을 담는다"`
   - `load_places()` 개수 → 121
   - `POI101` → `서울숲공원`, `POI009` → `광화문·덕수궁`

#### 이름 매칭
5. [x] `[NEW]` `tests/test_crowd.py` — `"공백만 다른 이름은 공식 장소로 조회한다"`
   - `"서울숲공원"` → `서울숲공원`
   - `"서울숲 공원"` → `서울숲공원`
6. [x] `[NEW]` `tests/test_crowd.py` — `"공식 이름과 다른 이름은 혼잡도 정보 없음과 비슷한 공식 이름 후보를 돌려준다"`
   - `"서울숲"` → `NOT_COVERED`, 후보에 `서울숲공원`
   - `"판교 아쿠아리움"` → `NOT_COVERED`, 후보 없음
   - 겹치는 공식 이름이 5개인 이름 → 후보 5개
   - 겹치는 공식 이름이 6개 이상인 이름 → 후보 5개
   - 후보를 돌려줄 때 → HTTP를 부르지 않는다

#### 도착 시각 혼잡도
7. [x] `[NEW]` `tests/test_crowd.py` — `"도착 시각이 속한 정시의 예측 혼잡도를 돌려준다"` — 기준 시각 09:35, 예측 11:00~22:00인 응답
   - 도착 10:59 → `CURRENT_BEFORE_FORECAST`, 현재 값, 기준 시각 09:35
   - 도착 11:00 → `FORECAST`, 11:00 예측 값
   - 도착 11:59 → `FORECAST`, 11:00 예측 값
   - 도착 22:59 → `FORECAST`, 22:00 예측 값
   - 도착 23:00 → `UNAVAILABLE`, `"예측 범위 밖"`
8. [x] `[NEW]` `tests/test_crowd.py` — `"예측이 없는 장소는 현재 혼잡도와 예측 없음을 돌려준다"`
   - `FCST_YN` `"N"` → `CURRENT_NO_FORECAST`, 현재 값
   - `FCST_YN` `"Y"` → `FORECAST`
9. [x] `[NEW]` `tests/test_crowd.py` — `"혼잡도를 받지 못하면 확인 불가와 키가 들어가지 않은 이유를 돌려준다"`
   - HTTP 500 → `"서울 API 호출 실패"`
   - 연결 오류 → `"서울 API 호출 실패"`
   - 재생 파일 없음 → `"저장된 응답 없음"`
   - 실제 모드에 키 없음 → `"SEOUL_API_KEY 없음"`, HTTP 호출 0회
   - 결과 코드 `ERROR-500` → 응답의 `RESULT.MESSAGE`
   - 행이 빈 응답 → 확인 불가
   - 모든 경우 → 이유 문장에 `"test-key"`가 없다
10. [x] `[NEW]` `tests/test_crowd.py` — `"실제 모드로 조회한 결과를 재생 모드에서 키 없이 같게 돌려준다"`
    - 실제 모드 조회 후 같은 기록 폴더로 재생 → 두 `CrowdResult`가 같다
    - UTC 02:00 도착 시각 → 서울 11:00 예측 값
    - 시간대가 없는 도착 시각 → `ValueError`

### 4-3. Phase 3

#### 도착 시각 날씨
11. [x] `[NEW]` `tests/test_weather.py` — `"도착 시각이 속한 정시의 기온, 강수 확률, 강수량을 돌려준다"` — 2026-12-10 00:00부터 168개 정시 응답
    - 도착 2026-12-10 11:30 → 11:00 행 값
    - 도착 2026-12-16 23:59 → 23:00 행 값
    - 도착 2026-12-17 00:00 → `UNAVAILABLE`, `"예보 범위 밖"`
12. [x] `[NEW]` `tests/test_weather.py` — `"날씨를 받지 못하면 확인 불가와 이유를 돌려준다"`
    - HTTP 500 → `"날씨 API 호출 실패"`
    - 재생 파일 없음 → `"저장된 응답 없음"`
    - `hourly`가 없는 응답 → `"응답 형식 오류"`
13. [x] `[NEW]` `tests/test_weather.py` — `"결과와 요청에는 소수 둘째 자리로 반올림한 좌표가 들어간다"`
    - 입력 37.5446, 127.0374 → 결과 37.54, 127.04, 요청 파라미터도 같은 값
    - 기록 파일 이름 → `weather/37.54_127.04.json`
    - 확인 불가 결과에도 → 좌표가 들어간다
14. [x] `[NEW]` `tests/test_weather.py` — `"실제 모드로 조회한 결과를 재생 모드에서 같게 돌려준다"`
    - 실제 모드 조회 후 재생 → 두 `WeatherResult`가 같다
    - 시간대가 없는 도착 시각 → `ValueError`

### 수동 확인

> 구현 후 노트북 터미널에서 `uv run python`으로 확인한다. 서울은 샘플 키, 날씨는 키 없이 실제 API를 부른다.

#### 혼잡도
- [x] 실제 모드, `SEOUL_API_KEY=sample`로 `get_crowd("광화문·덕수궁", 오늘 정시+2시간)`을 부르면 `FORECAST`와 혼잡도 단계가 나온다. `fixtures/api/seoul/POI009.json`이 새로 저장된다.
- [x] 저장된 `POI009.json`에 `sample` 문자열이 없다.
- [x] 재생 모드로 같은 호출을 하면 네트워크 없이 같은 결과가 나온다.
- [x] `get_crowd("서울숲", ...)`은 `NOT_COVERED`와 후보 `서울숲공원`을 돌려준다.

#### 날씨
- [x] 실제 모드로 `get_weather(37.40, 127.13, 내일 11:00)`을 부르면 기온과 강수 확률이 나온다. `fixtures/api/weather/37.40_127.13.json`이 저장된다.
- [x] 재생 모드로 같은 호출을 하면 같은 결과가 나온다.

---

## 5. Prerequisites

- 서울 열린데이터 키가 없다. 실제 모드 혼잡도 확인은 샘플 키로 광화문·덕수궁만 한다(Dec-4).
- 121곳 목록 원본은 `/private/tmp/claude-501/s/037823865338/scratchpad/t3/list.xlsx`다. 지워졌으면 서울 열린데이터 OA-21285 페이지의 장소 목록 파일을 다시 받는다.
- 새 의존성은 없다. `httpx`는 T1에서 설치했다.

### 배포 전 작업

- 없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| 공식 이름 | 서울시 121곳 목록의 `AREA_NM` | `Place.name` |
| 비슷한 공식 이름 후보 | 공백을 지운 이름끼리 한쪽이 다른 쪽을 포함하는 공식 이름 | `similar_names()` |
| 기록 파일 | 실제 모드가 저장하고 재생 모드가 읽는 응답 본문 파일 | `Recorder.get_json()`의 `record` |
| 기준 시각 | 혼잡도 값이 가리키는 시각. 예측은 `FCST_TIME`, 현재 값은 `PPLTN_TIME` | `CrowdResult.basis_time` |
| 확인 불가 | 값을 받지 못했거나 범위 밖이라 답할 수 없는 상태 | `CrowdStatus.UNAVAILABLE`, `WeatherStatus.UNAVAILABLE` |

---

## 7. Backlog

- 7-1. `crowd`, `weather` 도구를 `@tool`로 감싸고, docstring과 비서가 읽을 결과 문장을 정한다 — 출처: Scope Out(T5)
- 7-2. 서울 키를 받으면 서울숲공원, 어린이대공원, 서울대공원 같은 장소의 실제 응답을 저장한다 — 출처: Scope Out(T10 시나리오)
- 7-3. 시나리오마다 다른 시각의 응답이 필요하면 `Recorder(root=...)`로 시나리오별 기록 폴더를 쓴다 — 출처: Scope Out(T10)
- 7-4. README에 Open-Meteo(CC-BY 4.0)와 서울 열린데이터 출처를 적는다 — 출처: Scope Out(T11)
- 7-5. 서울 API 오류 응답에서 `RESULT`가 최상위에 오는지, 목록 키 아래에 오는지 키를 받은 뒤 확인한다. 지금 구현은 최상위 `RESULT`를 읽는다 — 출처: 자체 검증
- 7-6. 실제 모드로 광화문·덕수궁을 다시 부르면 테스트가 읽는 `fixtures/api/seoul/POI009.json`을 덮어써 테스트가 깨진다. 테스트용 응답을 `tests/` 아래로 옮길지 정한다 — 출처: 수동 확인(2026-12-10)
