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
    except (KeyError, ValueError, IndexError):
        return WeatherResult(lat, lon, WeatherStatus.UNAVAILABLE, reason="응답 형식 오류")
