import html
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

import httpx

from airang.config import MissingKeyError, Settings
from airang.tools.recorder import Recorder

BLOG_URL = "https://naverapihub.apigw.ntruss.com/search/v1/blog"
DISPLAY = 3
EXAMPLE_COUNT = 1
NAVER_LABEL = "네이버 블로그 검색결과"
EXAMPLE_LABEL = "예시 데이터(재생 모드)"
SORT_LABELS = {"sim": "관련도순", "date": "최신순"}
# 네이버가 검색어를 강조한 <b>는 지우지 않고 터미널 굵은 글씨로 그린다
BOLD, PLAIN = "\x1b[1m", "\x1b[22m"
BOX_BOTTOM = "└" + "─" * 30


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
    is_example: bool = False


def search_blog(query: str, sort: BlogSort, recorder: Recorder,
                settings: Settings) -> BlogResult:
    query = query.strip()
    if not query:
        return _unavailable(query, sort, "검색어 없음")
    if recorder.mode == "replay":
        return BlogResult(query, sort, BlogStatus.FOUND, _examples(query), is_example=True)
    params = {"query": query, "display": DISPLAY, "start": 1, "sort": sort.value}
    try:
        headers = {"X-NCP-APIGW-API-KEY-ID": settings.require("naver_client_id"),
                   "X-NCP-APIGW-API-KEY": settings.require("naver_client_secret")}
        data = recorder.fetch_json(BLOG_URL, params, headers)
        posts = tuple(_post(it) for it in data["items"])
    except httpx.HTTPError:
        return _unavailable(query, sort, "블로그 검색 API 호출 실패")
    except MissingKeyError:
        return _unavailable(query, sort, "네이버 키 없음")
    except (KeyError, TypeError, ValueError):
        return _unavailable(query, sort, "응답 형식 오류")
    if not posts:
        return BlogResult(query, sort, BlogStatus.EMPTY)
    return BlogResult(query, sort, BlogStatus.FOUND, posts)


def blog_lines(result: BlogResult) -> list[str]:
    label = EXAMPLE_LABEL if result.is_example else NAVER_LABEL
    if result.status != BlogStatus.FOUND:
        reason = f": {result.reason}" if result.reason else ""
        return [f"[{label}] {result.query} — {result.status}{reason}"]
    lines = [f"┌─ {label} · {SORT_LABELS[result.sort.value]} {len(result.posts)}건", f"│ 검색어: {result.query}"]
    for n, it in enumerate(result.posts, 1):
        day = f" ({it.posted_on:%Y-%m-%d})" if it.posted_on else ""
        lines += ["│", f"│ {n}. {_render(it.title)}{day}", f"│    {_render(it.summary)}", f"│    {it.link}"]
    return lines + [BOX_BOTTOM]


def _unavailable(query: str, sort: BlogSort, reason: str) -> BlogResult:
    return BlogResult(query, sort, BlogStatus.UNAVAILABLE, reason=reason)


def _examples(query: str) -> tuple[BlogPost, ...]:
    return tuple(BlogPost(f"[예시] {query} 후기 {n}", "재생 모드에서 보여 주는 예시 글입니다. 실제 블로그 글이 아닙니다.",
                          f"https://example.com/airang/{n}", None)
                 for n in range(1, EXAMPLE_COUNT + 1))


def _post(item: dict) -> BlogPost:
    return BlogPost(item["title"], item["description"], item["link"], _parse_date(item.get("postdate")))


def _render(text: str) -> str:
    return html.unescape(text.replace("<b>", BOLD).replace("</b>", PLAIN))


def _parse_date(text: str | None) -> date | None:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except (TypeError, ValueError):
        return None
