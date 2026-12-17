# 블로그 검색 약관 대응

> 네이버 블로그 검색결과를 비서(Gemini)에게 주지 않고 부모 화면에 그대로 보여 준다. 부모가 후기를 읽고 가 보고 싶은 곳을 말하면 기존 후보 질문 흐름으로 이어진다. 블로그 검색은 NAVER API HUB로 옮기고, 결과는 어디에도 저장하지 않는다.

---

## 1. Context

### 배경

- 네이버 검색 API 특약이 2026-09-07에 바뀌었다. 개발자센터 공지 33400 원문을 2026-12-11에 확인했다.
- 지금 `search_blog_posts`는 글 10개의 제목, 요약, 링크를 비서에게 돌려준다. 실제 모드는 응답을 `fixtures/api/blog/`에 녹화한다.
- 부모가 후기를 직접 읽고 장소를 고른다(Dec-1). 수요일 탐색은 결과를 보여 주고 끝난다(Dec-2).

### 외부 제약

- 특약 2.2: 검색결과는 독립적으로, 가공 없이 노출한다. 순위와 내용을 바꾸지 않는다. 원본 출처를 표시하고 원본 링크를 준다.
- 특약 2.3: 데이터를 복사·저장·캐싱하지 않는다. 데이터를 AI에 입력하거나 학습·평가·노출에 쓰지 않는다.
- 특약 2.4: 캐싱은 기기 24시간, 서버 이력 조회 21일까지만 허용된다.
- 개발자센터는 2026-07-31부터 검색 API 신규 신청을 막았다. 새 키는 NAVER API HUB에서 받는다.
- NAVER API HUB 블로그 검색: `GET https://naverapihub.apigw.ntruss.com/search/v1/blog`. 헤더는 `X-NCP-APIGW-API-KEY-ID`와 `X-NCP-APIGW-API-KEY`다. 파라미터 `query`, `display`, `start`, `sort`는 그대로다. 응답 `items`의 `title`, `link`, `description`, `bloggername`, `postdate`도 그대로다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 블로그 검색결과의 제목, 요약, 링크는 비서에게 전달되지 않는다 | 특약 2.3 AI 입력 금지를 어긴다 | `[사용자확인]` |
| 블로그 검색결과는 파일, 녹화, 실행 기록, 체크포인트에 저장되지 않는다 | 특약 2.3 저장 금지를 어기고 공개 저장소에 올라갈 수 있다 | `[사용자확인]` |
| 부모에게 보이는 네이버 결과는 "네이버 블로그 검색결과" 표시와 함께 네이버가 준 순서와 내용 그대로, 원문 링크를 붙여 보인다 | 특약 2.2를 어긴다 | `[문서]` |
| 재생 모드의 예시 글은 "예시 데이터(재생 모드)"로 표시되고 네이버 결과로 표시되지 않는다 | 지어낸 글이 실제 후기로 보인다 | `[사용자확인]` |
| 수요일 정기 탐색은 후보 질문을 하지 않는다 | 블로그를 보지 않은 비서가 근거 없이 후보를 묻는다 | `[사용자확인]` |
| 후보 추가와 출발 알림 등록은 부모가 승인한 뒤에만 실행된다 | 외부 행동 전 승인 요건을 어긴다 | `[문서]` |

### 기존 패턴

- 외부 호출은 `Recorder`(`airang/tools/recorder.py`)를 거친다. 실제 모드는 응답을 녹화하고 재생 모드는 녹화를 읽는다.
- 도구는 `build_tools(deps, now, log)` 안의 `@tool` 함수다. 결과는 `ToolLog`에 쌓는다.
- 묻기 전에 코드가 검사해서 막으면 `"코드 검사로 묻지 않음: {이유}"`를 비서에게 돌려준다(`Assistant._settle()`, `_check_question()`).
- 화면은 `StepResult`만 읽어 출력한다(T6 Dec-13). `ChatSession._step()`, `cli._print_step()`.

### 기존 코드의 함정

#### 함정 1. 도구가 블로그 결과 전체를 비서에게 돌려준다

**현재 코드**
- `airang/assistant/tools.py` `search_blog_posts()` — `return _dump(result)`

**왜 문제인가**: 글 10개의 제목, 요약, 링크가 Gemini에 들어가 특약 2.3을 어긴다.

**→ 신규는**
1. 도구는 `blog_notice(result)` 문장만 돌려준다. 글 내용은 들어가지 않는다(Dec-1).
2. 결과는 `log.blog`에 쌓고 `StepResult.blog_results`로 화면에 간다(Dec-8).

**기존 코드**: 이번에 고친다(Dec-1).

#### 함정 2. 실제 모드의 블로그 응답이 녹화된다

**현재 코드**
- `airang/tools/blog.py` `search_blog()` — `recorder.get_json(f"blog/{sort.value}/{name}.json", ...)`
- `airang/tools/recorder.py` `Recorder.get_json()` — 실제 모드에서 응답을 파일로 쓴다

**왜 문제인가**: 특약 2.3 저장 금지를 어긴다. `fixtures/`는 `.gitignore`에 없어 공개 저장소에 올라갈 수 있다.

**→ 신규는**
1. 블로그는 녹화하지 않는 `Recorder.fetch_json()`을 쓴다(Dec-4).
2. 재생 모드는 Recorder를 거치지 않고 예시 글을 만든다(Dec-3).
3. `.gitignore`에 `runs/`와 `fixtures/api/blog/`를 넣는다.

**기존 코드**: `get_json()`은 서울 도시데이터와 날씨가 계속 쓰므로 그대로 둔다.

#### 함정 3. `ToolLog`가 실행마다 버려진다

**현재 코드**
- `airang/assistant/runner.py` `Assistant._agent()` — `build_agent(..., ToolLog(), ...)`

**왜 문제인가**: 도구가 `log.blog`에 쌓아도 아무도 읽지 않는다.

**→ 신규는**: `_send()`와 `answer()`가 `ToolLog`를 만들어 `_agent()`에 넘기고, 끝나면 `log.blog`를 `StepResult.blog_results`에 담는다(Dec-8).

**기존 코드**: 이번에 고친다.

#### 함정 4. 비서가 블로그 링크를 적는 칸이 있다

**현재 코드**
- `airang/assistant/judgement.py` `Evidence.blog_link`
- `airang/assistant/tools.py` `propose_candidate()` — "source는 블로그 링크 또는 '부모'"
- `airang/assistant/runner.py` `_candidate_approval()` — `store.propose(place_name, args.get("source", "부모"))`

**왜 문제인가**: 비서가 결과를 볼 수 없으므로 그 칸의 링크는 지어낸 것이다.

**→ 신규는**: `Evidence.blog_link`를 지운다. 후보 출처는 코드가 `"부모"`로 저장한다(Dec-6).

**기존 코드**: 이번에 고친다.

## 2. Scope

### In
- `airang/tools/blog.py`: NAVER API HUB 호출, 녹화 없음, 재생 모드 예시 글, `blog_lines()`.
- `airang/tools/recorder.py`: `Recorder.fetch_json()`.
- `airang/assistant/tools.py`: `search_blog_posts`가 `blog_notice()`만 돌려준다. `propose_candidate` 설명.
- `airang/assistant/runner.py`: `StepResult.blog_results`, 정기 탐색 후보 막기, 후보 출처 `"부모"`, `SEARCH_MESSAGE`.
- `airang/assistant/judgement.py`: `Evidence.blog_link` 삭제.
- `airang/assistant/prompt.py`: 블로그 관련 문장.
- `airang/chat.py`, `airang/cli.py`: 블로그 결과 출력.
- `.gitignore`, `.env.example`.

### Out
- 텔레그램에서 블로그 결과 보여 주기 → 7-1. 텔레그램(T7~T9)에서 같은 `blog_results`를 메시지로 바꾼다.
- 블로그 결과를 21일 보관하는 이력 기능 → 7-2. 실행 기록에는 검색어와 글 수만 남긴다(Dec-4).
- NAVER API HUB 약관 원문 확인 → 7-3. 개발자센터 특약을 기준으로 만든다.

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|------|----------|------|
| 1 | 블로그 검색 교체 | 4-1~4-5 통과 | done |
| 2 | 비서에게서 블로그 결과 떼기 | 4-6~4-9 통과 | done |
| 3 | 화면에 블로그 결과 보이기 | 4-10~4-11 통과 | done |

정비 해당 없음 — 블로그 도구의 반환값, `StepResult`의 필드 하나, 화면의 출력 몇 줄을 바꾸는 것으로 들어간다. 갈래가 늘어나는 구조가 아니다.

### Phase 1. 블로그 검색 교체

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `airang/tools/recorder.py` | `Recorder.fetch_json(url, params, headers)` |
| `airang/tools/blog.py` | `BLOG_URL`, `BlogResult.is_example`, `search_blog()`, `_examples()`, `blog_lines()`, `NAVER_LABEL`, `EXAMPLE_LABEL` |

#### 비즈니스 로직

`search_blog(query, sort, recorder, settings)`
1. 검색어 앞뒤 공백을 지운다. 비면 "검색어 없음"으로 확인 불가다.
2. 재생 모드면 검색어로 만든 예시 글 3개를 `is_example=True`로 돌려준다. 키와 네트워크를 쓰지 않는다.
3. 실제 모드면 `settings.require()`로 키를 읽는다. `recorder.fetch_json()`으로 API HUB를 부른다. 응답은 파일로 쓰지 않는다.
4. 실패 이유 문장은 지금과 같다. 호출 실패는 "블로그 검색 API 호출 실패", 키 없음은 "네이버 키 없음", 형식 오류는 "응답 형식 오류"다.

`blog_lines(result)`는 화면에 보일 줄 목록을 만든다.
- 첫 줄: `[네이버 블로그 검색결과] {검색어}`. 예시면 `[예시 데이터(재생 모드)] {검색어}`.
- 확인 불가나 결과 없음이면 첫 줄 뒤에 ` — {상태}`와 이유를 붙이고 끝난다.
- 글마다 `{번호}. {제목} ({작성일})`, `   {요약}`, `   {링크}` 세 줄이다. 순서는 응답 순서 그대로다. 작성일이 없으면 괄호를 뺀다.

#### 코드 스니핏

```python
# airang/tools/recorder.py
    def fetch_json(self, url: str, params: dict, headers: dict) -> dict:
        response = self._http.get(url, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
```

```python
# airang/tools/blog.py
BLOG_URL = "https://naverapihub.apigw.ntruss.com/search/v1/blog"
EXAMPLE_COUNT = 3
NAVER_LABEL = "네이버 블로그 검색결과"
EXAMPLE_LABEL = "예시 데이터(재생 모드)"


@dataclass(frozen=True)
class BlogResult:
    query: str
    sort: BlogSort
    status: BlogStatus
    posts: tuple[BlogPost, ...] = ()
    reason: str | None = None
    is_example: bool = False


def search_blog(query: str, sort: BlogSort, recorder: Recorder, settings: Settings) -> BlogResult:
    query = query.strip()
    if not query:
        return _unavailable(query, sort, "검색어 없음")
    if recorder.mode == "replay":
        return BlogResult(query, sort, BlogStatus.FOUND, _examples(query), is_example=True)
    params = {"query": query, "display": DISPLAY, "start": 1, "sort": sort.value}
    try:
        headers = {"X-NCP-APIGW-API-KEY-ID": settings.require("naver_client_id"),
                   "X-NCP-APIGW-API-KEY": settings.require("naver_client_secret")}
        posts = tuple(_post(it) for it in recorder.fetch_json(BLOG_URL, params, headers)["items"])
    except httpx.HTTPError:
        return _unavailable(query, sort, "블로그 검색 API 호출 실패")
    except MissingKeyError:
        return _unavailable(query, sort, "네이버 키 없음")
    except (KeyError, TypeError, ValueError):
        return _unavailable(query, sort, "응답 형식 오류")
    if not posts:
        return BlogResult(query, sort, BlogStatus.EMPTY)
    return BlogResult(query, sort, BlogStatus.FOUND, posts)


def _examples(query: str) -> tuple[BlogPost, ...]:
    return tuple(BlogPost(f"[예시] {query} 후기 {n}", "재생 모드에서 보여 주는 예시 글입니다. 실제 블로그 글이 아닙니다.",
                          f"https://example.com/airang/{n}", None)
                 for n in range(1, EXAMPLE_COUNT + 1))


def blog_lines(result: BlogResult) -> list[str]:
    head = f"[{EXAMPLE_LABEL if result.is_example else NAVER_LABEL}] {result.query}"
    if result.status != BlogStatus.FOUND:
        reason = f": {result.reason}" if result.reason else ""
        return [f"{head} — {result.status}{reason}"]
    lines = [head]
    for n, it in enumerate(result.posts, 1):
        day = f" ({it.posted_on:%Y-%m-%d})" if it.posted_on else ""
        lines += [f"{n}. {it.title}{day}", f"   {it.summary}", f"   {it.link}"]
    return lines
```

### Phase 2. 비서에게서 블로그 결과 떼기

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `airang/assistant/tools.py` | `blog_notice()`, `search_blog_posts` 반환값, `propose_candidate` 설명 |
| `airang/assistant/runner.py` | `StepResult.blog_results`, `SEARCH_MESSAGE`, `SEARCH_NO_CANDIDATE`, `_send(..., ask_candidates)`, `answer()`, `scheduled()`, `_agent(..., log)`, `_settle(..., ask_candidates)`, `_check_question(..., ask_candidates)`, `_candidate_approval()` |
| `airang/assistant/judgement.py` | `Evidence.blog_link` 삭제 |
| `airang/assistant/prompt.py` | 블로그 문장 |

#### 비즈니스 로직

- `search_blog_posts`는 결과를 `log.blog`에 쌓고 `blog_notice(result)`만 돌려준다.
  - 확인됨: "블로그 검색결과 {N}개를 부모에게 보여 줬습니다. 비서는 글 내용을 볼 수 없습니다. 부모가 가 보고 싶은 곳을 말하면 후보로 물어보세요."
  - 결과 없음: "블로그 검색 결과가 없다고 부모에게 보여 줬습니다."
  - 확인 불가: "블로그 검색 확인 불가: {이유}"
- `_send()`와 `answer()`는 실행마다 `ToolLog`를 만들어 `_agent()`에 넘긴다. `_settle()` 뒤에 `blog_results=tuple(log.blog)`를 결과에 담는다.
- `scheduled("search")`는 `_send(SEARCH_MESSAGE, ..., ask_candidates=False)`로 실행한다. 이 실행에서 `propose_candidate`는 `SEARCH_NO_CANDIDATE`로 막혀 비서에게 "코드 검사로 묻지 않음: 정기 탐색에서는 후보를 묻지 않음"이 돌아간다.
- `scheduled("recommend")`, `start()`, `say()`는 `ask_candidates=True`다.
- 후보 출처는 비서가 적은 `source`와 상관없이 `"부모"`로 저장한다.
- 프롬프트는 "블로그 결과는 부모에게만 보이고 비서는 볼 수 없다. 블로그 글 내용을 아는 것처럼 말하지 않는다"를 담는다.

#### 코드 스니핏

```python
# airang/assistant/tools.py
def blog_notice(result: BlogResult) -> str:
    if result.status == BlogStatus.FOUND:
        return (f"블로그 검색결과 {len(result.posts)}개를 부모에게 보여 줬습니다. 비서는 글 내용을 볼 수 없습니다. "
                "부모가 가 보고 싶은 곳을 말하면 후보로 물어보세요.")
    if result.status == BlogStatus.EMPTY:
        return "블로그 검색 결과가 없다고 부모에게 보여 줬습니다."
    return f"블로그 검색 확인 불가: {result.reason}"

    @tool
    def search_blog_posts(query: str, latest: bool = False) -> str:
        """네이버 블로그를 검색해 결과를 부모에게 바로 보여 준다. 비서에게는 보여 준 글 수만 돌아온다.
        latest가 참이면 최신순, 거짓이면 정확도순이다."""
        result = search_blog(query, BlogSort.LATEST if latest else BlogSort.RELEVANCE, deps.recorder, deps.settings)
        log.blog.append(result)
        return blog_notice(result)
```

```python
# airang/assistant/runner.py
SEARCH_MESSAGE = ("주중 탐색 시각입니다. 사는 곳 주변에서 아이와 갈 만한 곳을 블로그에서 찾아 부모에게 보여 주세요. "
                  "후보는 묻지 말고, 가 보고 싶은 곳이 있으면 말해 달라고 해 주세요.")
SEARCH_NO_CANDIDATE = "정기 탐색에서는 후보를 묻지 않음"


@dataclass(frozen=True)
class StepResult:
    ...
    run_file: Path | None
    blog_results: tuple[BlogResult, ...] = ()


    def _send(self, message, now, thread_id, step, before, ask_candidates: bool = True) -> StepResult:
        log = ToolLog()
        agent = self._agent(thread_id, step, now, log)
        config = _config(thread_id, self._callbacks)
        state = agent.invoke({"messages": [{"role": "user", "content": user_text(message, now)}]}, config)
        result = self._settle(agent, config, state, now, before, thread_id, step, ask_candidates)
        return self._recorded(replace(result, blog_results=tuple(log.blog)), now, message)

    def _check_question(self, interrupt, state, now, thread_id, ask_candidates):
        args = interrupt.value["args"]
        if interrupt.value["name"] == "schedule_departure":
            reason, approval, message = self._departure_approval(args, state, now)
        elif not ask_candidates:
            return SEARCH_NO_CANDIDATE, None
        else:
            reason, approval, message = self._candidate_approval(args, now)
        ...

    def _candidate_approval(self, args, now):
        ...
        store.propose(place_name, "부모")
```

`answer()`도 `log = ToolLog()`를 만들어 `_agent(paused.thread_id, step, now, log)`에 넘긴다. 결과에 `blog_results=tuple(log.blog)`를 담는다. `answer()`의 `_settle()`은 `ask_candidates=True`다.

### Phase 3. 화면에 블로그 결과 보이기

#### 구현 대상 파일

| 파일 | 내용 |
|---|---|
| `airang/chat.py` | `ChatSession._step()`에서 `blog_lines()` 출력 |
| `airang/cli.py` | `_print_step()`에서 `blog_lines()` 출력 |
| `.gitignore` | `runs/`, `fixtures/api/blog/` |
| `.env.example` | 네이버 키 설명을 NAVER API HUB로 |

#### 비즈니스 로직

- 블로그 결과는 판단 메시지보다 먼저 보인다. 결과가 여럿이면 검색한 순서대로 보인다.
- 결과 묶음과 판단 메시지 사이에는 빈 줄을 하나 둔다. 검색결과를 독립적으로 보이기 위해서다.

#### 코드 스니핏

```python
# airang/chat.py
    def _step(self, result: StepResult, later: bool) -> None:
        for it in result.blog_results:
            for line in blog_lines(it):
                self._show(line)
            self._show("")
        if result.judgement is not None:
            self._show(result.judgement.message)
        ...
```

`cli._print_step()`도 같은 순서로 `print()`한다.

## 4. Verification

### 4-1. Phase 1

#### API HUB 호출

1. [x] `[NEW]` `tests/test_blog.py` — `"실제 모드는 API HUB 주소로 검색어와 정렬과 개수 10을 API HUB 키 헤더와 함께 보낸다"`
   - 기존 `test_실제_모드는_검색어와_정렬과_개수_10을_네이버_키_헤더와_함께_보낸다`를 이 규칙으로 바꾼다

#### 저장 금지

2. [x] `[NEW]` `tests/test_blog.py` — `"실제 모드의 블로그 응답은 파일로 저장하지 않는다"`
   - 결과 있음, 결과 0건, `items` 없는 응답 → 녹화 폴더에 파일이 없다
   - 기존 `test_재생_모드는_키_없이_저장한_응답으로_실제_모드와_같은_결과를_돌려준다`, `test_기록_파일_이름은_…`, `test_검색하지_못하면_…`의 `saved` 확인은 이 규칙으로 바꾼다
3. [x] `[NEW]` `tests/test_recorder.py` — `"녹화하지 않는 호출은 응답을 돌려주고 파일을 쓰지 않는다"`

#### 재생 모드 예시

4. [x] `[NEW]` `tests/test_blog.py` — `"재생 모드는 키와 네트워크 없이 검색어로 만든 예시 글 3개를 예시 데이터로 돌려준다"`
   - 검색어 "수원 아이랑" → 글 3개, `is_example`이 참, 요청 0건
   - 검색어 "  " → "검색어 없음" 확인 불가

#### 화면 줄

5. [x] `[NEW]` `tests/test_blog.py` — `"보일 줄은 출처 표시 뒤에 응답 순서 그대로 제목, 작성일, 요약, 링크를 담는다"`
   - 네이버 결과 2건 → 첫 줄 `[네이버 블로그 검색결과] {검색어}`, 1번이 응답 첫 글
   - 예시 결과 → 첫 줄 `[예시 데이터(재생 모드)] {검색어}`, "네이버" 글자가 없다
   - 확인 불가 → 한 줄 `[네이버 블로그 검색결과] {검색어} — 확인 불가: 네이버 키 없음`
   - 작성일 없는 글 → 제목 줄에 괄호가 없다

- [x] `[REGRESSION]` `tests/test_blog.py`의 상태, 공백, 지시 문장, 태그, 작성일 테스트

### 4-2. Phase 2

#### 비서에게 주지 않기

6. [x] `[NEW]` `tests/test_runner.py` — `"블로그 검색은 비서에게 글 수만 알리고 글은 부모에게 보일 결과로 돌려준다"`
   - 비서가 `search_blog_posts`를 부름(재생 모드) → 결과 메시지 어디에도 예시 글 제목과 링크가 없다
   - 비서에게 돌아간 도구 결과는 "블로그 검색결과 3개를 부모에게 보여 줬습니다"로 시작한다
   - `StepResult.blog_results`에 그 검색 결과 하나가 있다
   - 같은 대화의 다음 `say()` 결과의 `blog_results`는 비어 있다
7. [x] `[NEW]` `tests/test_agent.py` — `"블로그 검색을 못 하면 비서에게 이유만 알린다"`
   - 확인 불가 → "블로그 검색 확인 불가: 네이버 키 없음", 결과 없음 → "블로그 검색 결과가 없다고 부모에게 보여 줬습니다."

#### 정기 탐색

8. [x] `[NEW]` `tests/test_runner.py` — `"정기 탐색은 후보 질문을 하지 않고, 부모 메시지에서는 후보를 묻는다"`
   - `scheduled("search")`에서 비서가 `propose_candidate` → 질문 없음, 비서에게 "코드 검사로 묻지 않음: 정기 탐색에서는 후보를 묻지 않음"
   - 같은 장소를 `say()`에서 `propose_candidate` → 질문 하나

#### 후보 출처

9. [x] `[NEW]` `tests/test_runner.py` — `"후보 출처는 비서가 적은 값과 상관없이 부모로 저장된다"`
   - `source="https://blog.naver.com/x/1"` → 후보 출처 "부모"

- [x] `[REGRESSION]` `tests/test_runner.py`, `tests/test_agent.py`, `tests/test_judgement.py`, `tests/test_runlog.py` 전체

### 4-3. Phase 3

#### 화면

10. [x] `[NEW]` `tests/test_chat.py` — `"대화에서 블로그 검색결과는 판단 메시지보다 먼저 출처 표시와 함께 보인다"`
    - 재생 모드 블로그 검색 → `[예시 데이터(재생 모드)]` 줄, 예시 글 줄, 빈 줄, 판단 메시지 순서
11. [x] `[NEW]` `tests/test_cli.py` — `"message 명령도 블로그 검색결과를 판단 메시지보다 먼저 보여 준다"`

- [x] `[REGRESSION]` `tests/test_chat.py`, `tests/test_cli.py` 전체

### 수동 확인

`AIRANG_MODE=real`, 시험용 `AIRANG_DB_PATH`·`AIRANG_CHECKPOINT_PATH`·`AIRANG_RUNS_DIR`로 `chat`에서 확인한다. NAVER API HUB 키를 `.env`에 넣은 뒤 한다.

#### 블로그
- ~~"수원에 아이랑 갈만한 곳 찾아줘"를 보낸다 → `[네이버 블로그 검색결과] …` 아래 글 목록이 보이고, 그 아래 비서 답이 블로그 내용을 인용하지 않는다.~~ 해당 없음: 2026-12-16 블로그 검색을 뺐다(2026-12-16-remove-blog-search Dec-1).
- ~~목록의 장소 하나를 "여기 가 보고 싶어: {장소}"로 보낸다 → 후보 추가 질문이 뜬다.~~ 해당 없음: 2026-12-16 블로그 검색을 뺐다(2026-12-16-remove-blog-search Dec-1).
- ~~`runs/`의 그 실행 기록에 글 제목과 링크가 없고, 검색어와 "블로그 검색결과 N개를 부모에게 보여 줬습니다"만 있다.~~ 해당 없음: 2026-12-16 블로그 검색을 뺐다(2026-12-16-remove-blog-search Dec-1).
- ~~`fixtures/api/blog/`가 생기지 않는다.~~ 해당 없음: 2026-12-16 블로그 검색을 뺐다(2026-12-16-remove-blog-search Dec-1).

#### 정기 탐색
- ~~`/run search` → 블로그 목록과 "가 보고 싶은 곳을 말해 달라"는 답이 나오고, 후보 질문은 뜨지 않는다.~~ 해당 없음: 2026-12-16 수요일 탐색 실행을 뺐다(2026-12-16-remove-blog-search Dec-2).

#### 재생 모드
- ~~`AIRANG_MODE=replay`로 `chat`에서 블로그를 검색하게 한다 → `[예시 데이터(재생 모드)]` 목록이 보인다.~~ 해당 없음: 2026-12-16 블로그 검색을 뺐다(2026-12-16-remove-blog-search Dec-1).

## 5. Prerequisites

- NAVER API HUB 키를 받아 `.env`의 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`에 넣는다. 수동 확인에만 필요하다.
- 자동 테스트는 재생 모드와 `httpx.MockTransport`로 돌린다.

### 배포 전 작업

없음

## 6. Glossary

| 용어 | 뜻 | 코드 |
|---|---|---|
| 블로그 검색결과 | 네이버 API HUB가 돌려준 글 목록. 부모에게만 보인다 | `BlogResult` |
| 예시 데이터 | 재생 모드에서 검색어로 만든 가짜 글. 네이버 결과가 아니라고 표시한다 | `BlogResult.is_example` |
| 보여 줬음 알림 | 비서에게 돌아가는 블로그 도구 결과. 글 수만 담는다 | `blog_notice()` |

## 7. Backlog

- 7-1. 텔레그램에서 `blog_results`를 메시지로 보여 주기 — 출처: Scope Out
- 7-2. 블로그 결과를 21일 보관하는 이력 기능 — 출처: Scope Out(Dec-4)
- 7-3. NAVER API HUB 쪽 약관 원문 확인 — 출처: Scope Out
- 7-4. 기존 테스트 가운데 녹화·재생 규칙을 확인하던 것은 새 규칙(저장 안 함, 예시 데이터)으로 바꾼다. 테스트를 지우지 않고 규칙 문장과 기대값을 바꾼다 — 출처: 4-1 2번
