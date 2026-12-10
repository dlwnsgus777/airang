import html
import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

import httpx

from airang.config import MissingKeyError, Settings
from airang.tools.recorder import Recorder, ReplayMissingError

BLOG_URL = "https://openapi.naver.com/v1/search/blog.json"
DISPLAY = 10
UNSAFE = re.compile(r'[/\\:*?"<>|]')
TAG = re.compile(r"<[^>]+>")


class BlogSort(StrEnum):
    RELEVANCE = "sim"
    LATEST = "date"


class BlogStatus(StrEnum):
    FOUND = "확인됨"
    EMPTY = "검색 결과 없음"
    UNAVAILABLE = "확인 불가"


@dataclass(frozen=True)
class BlogPost:
    title: str
    summary: str
    link: str
    posted_on: date | None


@dataclass(frozen=True)
class BlogResult:
    query: str
    sort: BlogSort
    status: BlogStatus
    posts: tuple[BlogPost, ...] = ()
    reason: str | None = None


def search_blog(query: str, sort: BlogSort, recorder: Recorder,
                settings: Settings) -> BlogResult:
    query = query.strip()
    if not query:
        return _unavailable(query, sort, "검색어 없음")
    params = {"query": query, "display": DISPLAY, "start": 1, "sort": sort.value}
    try:
        headers = None
        if recorder.mode == "real":
            headers = {"X-Naver-Client-Id": settings.require("naver_client_id"),
                       "X-Naver-Client-Secret": settings.require("naver_client_secret")}
        name = UNSAFE.sub("", "_".join(query.split()))
        data = recorder.get_json(f"blog/{sort.value}/{name}.json", BLOG_URL, params, headers)
        posts = tuple(_post(it) for it in data["items"])
    except httpx.HTTPError:
        return _unavailable(query, sort, "블로그 검색 API 호출 실패")
    except ReplayMissingError:
        return _unavailable(query, sort, "저장된 응답 없음")
    except MissingKeyError:
        return _unavailable(query, sort, "네이버 키 없음")
    except (KeyError, TypeError, ValueError):
        return _unavailable(query, sort, "응답 형식 오류")
    if not posts:
        return BlogResult(query, sort, BlogStatus.EMPTY)
    return BlogResult(query, sort, BlogStatus.FOUND, posts)


def _unavailable(query: str, sort: BlogSort, reason: str) -> BlogResult:
    return BlogResult(query, sort, BlogStatus.UNAVAILABLE, reason=reason)


def _post(item: dict) -> BlogPost:
    return BlogPost(_clean(item["title"]), _clean(item["description"]),
                    item["link"], _parse_date(item.get("postdate")))


def _clean(text: str) -> str:
    return html.unescape(TAG.sub("", text))


def _parse_date(text: str | None) -> date | None:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except (TypeError, ValueError):
        return None
