# 서울시 키 없이 광화문·덕수궁 혼잡도 조회

> OpenAI 키만 있는 심사자도 실제 모드에서 실시간 혼잡도부터 출발 추천까지 볼 수 있게 한다.

---

## 1. Context

### 배경

- 아이랑은 출발 추천 전에 서울시 실시간 도시데이터(`citydata_ppltn`)로 도착 시각의 혼잡도를 확인한다.
- 실제 모드에서 `SEOUL_API_KEY`가 없으면 모든 장소가 확인 불가가 된다.
- 혼잡도가 확인 불가이면 비서는 출발 추천을 보류한다.
- 서울시 API는 키 자리에 `sample`을 넣어도 응답한다.
- `sample` 키는 요청한 장소와 상관없이 광화문·덕수궁(POI009)의 실시간 데이터만 돌려준다. 2026-12-15에 직접 확인했다.
- 다른 참가자 저장소 18곳은 모두 키 없이 기본 재현이 된다.
- 그중 모델 말고 외부 서비스 키를 쓰는 곳도 그 키를 선택 항목으로 둔다.
- 재생 모드는 지금도 키 없이 돌아간다. 이번 작업은 실제 모드만 바꾼다.

### 외부 제약

- 서울시 API 주소 형식 `http://openapi.seoul.go.kr:8088/{키}/json/citydata_ppltn/1/5/{장소명}`은 그대로 쓴다.
- `CrowdResult`의 필드와 `CrowdStatus` 값은 바꾸지 않는다. 승인 질문 검사와 화면이 이 값을 읽는다.
- 마감은 2026-12-21 20:00이다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 서울시 키가 없을 때 `sample` 키로 조회하는 장소는 광화문·덕수궁뿐이다. | 다른 장소에 광화문·덕수궁 혼잡도를 보여 주어 잘못된 출발 추천을 한다. | `[사용자확인]` |
| 서울시 키가 있으면 광화문·덕수궁도 그 키로 조회한다. | 키를 넣은 사용자가 `sample` 키의 호출 제한을 받는다. | `[사용자확인]` |
| 서울시 키가 없고 장소가 광화문·덕수궁이 아니면 서울시 API를 부르지 않는다. | 받을 수 없는 요청을 보내고 실패 사유가 흐려진다. | `[코드추론]` |
| 혼잡도 결과의 사유에는 키 값이 들어가지 않는다. | 화면과 실행 기록에 키가 남는다. | `[코드추론]` |

### 기존 패턴

- 장소 이름은 `match_place()`로 공식 장소 `Place(code, name)`를 찾는다 — `airang/tools/crowd.py`
- 실제 모드의 키는 `Settings.require("seoul_api_key")`로 읽고, 비어 있으면 `MissingKeyError`가 난다 — `airang/config.py`
- 확인 불가 결과는 `_unavailable(place_name, place, reason)`으로 만든다 — `airang/tools/crowd.py`
- 테스트는 `httpx.MockTransport`로 받은 요청을 모으는 `make_http(requests, data)`를 쓴다 — `tests/test_crowd.py`

### 기존 코드의 함정

#### 함정 1. 실제 모드 응답이 git에 올라간 재생용 파일을 덮어쓴다

**현재 코드**
- `airang/tools/recorder.py:33` — 실제 모드 응답을 `fixtures/api/{record}`에 저장한다.

**왜 문제인가**: 실제 모드로 광화문·덕수궁을 한 번 조회하면 git에 올라간 `fixtures/api/seoul/POI009.json`이 바뀐다.

**→ 신규는**: 수동 확인은 `fixtures/api`가 아닌 곳에서 하거나, 확인 뒤 `git status`로 바뀐 재생용 파일을 되돌린다.

**기존 코드**: 고치지 않는다. 키 선택과 다른 문제라서 따로 고친다. Dec-8

---

## 2. Scope

- **In**: 서울시 키가 없을 때 광화문·덕수궁을 `sample` 키로 조회한다.
- **In**: 키가 없을 때 다른 장소의 사유 문구를 바꾼다.
- **In**: `.env.example`에 키마다 필수·선택과 비울 때의 동작을 적는다.
- **Out**: README의 키 안내와 재현 방법 → 7-1
- **Out**: `runs/` 실행 기록 공개 → 7-2
- **Out**: 실제 모드가 재생용 파일을 덮어쓰는 문제 → 7-3

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 서울시 키가 없을 때 광화문·덕수궁을 `sample` 키로 조회 | 4-1 통과 | done |
| 2 | `.env.example`에 키 안내 | 4-2 확인 | done |

정비 해당 없음 — `get_crowd`에서 URL을 만드는 자리의 키 선택만 바꾸면 된다.

### Phase 1. 서울시 키가 없을 때 광화문·덕수궁을 `sample` 키로 조회

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/tools/crowd.py` | `get_crowd`에서 키가 없고 장소가 POI009이면 `SAMPLE_KEY`를 쓴다. 다른 장소는 `NO_KEY_REASON`으로 확인 불가를 돌려준다. |
| `tests/test_crowd.py` | 새 테스트 1개를 쓰고, 기존 테스트 2개의 장소를 서울숲공원으로 바꾼다. (Dec-3) |

**비즈니스 로직**

- 재생 모드는 바뀌지 않는다.
- 실제 모드에서 `Settings.require("seoul_api_key")`가 키를 돌려주면 그 키로 부른다.
- 키가 없어 `MissingKeyError`가 나고 장소 코드가 `POI009`이면 `SAMPLE_KEY`로 부른다. (Dec-1)
- 키가 없고 장소가 `POI009`가 아니면 서울시 API를 부르지 않고 `NO_KEY_REASON`으로 확인 불가를 돌려준다. (Dec-2)
- `sample` 키 응답은 다른 응답과 똑같이 `_pick()`으로 고르고, 따로 표시하지 않는다. (Dec-6)
- 키를 고르는 코드는 `get_crowd` 안에 둔다. (Dec-7)

**코드 스니핏**

```python
SEOUL_URL = "http://openapi.seoul.go.kr:8088/{key}/json/citydata_ppltn/1/5/{name}"
# 서울시 공개 sample 키는 요청한 장소와 상관없이 광화문·덕수궁만 돌려준다
SAMPLE_KEY = "sample"
SAMPLE_PLACE_CODE = "POI009"
NO_KEY_REASON = "SEOUL_API_KEY 없음 — 키 없이는 광화문·덕수궁만 조회됩니다"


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
        return _unavailable(place_name, place, NO_KEY_REASON)
    except (KeyError, ValueError, IndexError):
        return _unavailable(place_name, place, "응답 형식 오류")
```

### Phase 2. `.env.example`에 키 안내

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `.env.example` | 키마다 필수·선택과 비울 때의 동작을 한 줄씩 적는다. |

**비즈니스 로직**

- `OPENAI_API_KEY`: 실제 모드에서만 필요하다. 재생 모드(`AIRANG_MODE=replay`)는 키 없이 돌아간다.
- `SEOUL_API_KEY`: 선택이다. 비우면 광화문·덕수궁만 실시간 혼잡도를 조회하고, 다른 장소는 확인 불가가 되어 출발 추천을 보류한다.
- `NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`: 선택이다. 비우면 블로그 검색만 빠진다.
- `LANGSMITH_API_KEY`: 선택이다. 비우면 실행 기록은 `runs/`에만 남는다.
- `TELEGRAM_BOT_TOKEN`: 선택이다. 텔레그램 봇을 쓸 때만 필요하다.
- 발급처 주소를 각 키 위에 적는다. 서울시 키는 `https://data.seoul.go.kr`의 일반 인증키다.

---

## 4. Verification

### 4-1. Phase 1

#### 키가 없을 때의 장소별 조회
1. [x] `[NEW]` `tests/test_crowd.py` — `"실제 모드에 키가 없으면 광화문·덕수궁은 sample 키로 서울 API를 불러 혼잡도를 돌려준다"`
   - 요청 URL → `http://openapi.seoul.go.kr:8088/sample/json/citydata_ppltn/1/5/광화문·덕수궁`
   - 결과 상태 → `CrowdStatus.FORECAST`
2. [x] `[REGRESSION]` `tests/test_crowd.py` `test_실제_모드는_키와_공식_이름으로_서울_API를_부른다` — `"실제 모드는 키와 공식 이름으로 서울 API를 부른다"`
   - 키 `test-key`, 광화문·덕수궁 → 요청 URL에 `test-key`가 들어가고 `sample`은 들어가지 않는다.
3. [x] `[NEW]` `tests/test_crowd.py` — 기존 `test_실제_모드에_키가_없으면_서울_API를_부르지_않는다`의 장소를 서울숲공원으로 바꾼다 — `"실제 모드에 키가 없으면 광화문·덕수궁이 아닌 곳은 서울 API를 부르지 않는다"` (Dec-3)
   - 서울숲공원 → 요청 0건
4. [x] `[NEW]` `tests/test_crowd.py` — 파라미터 테스트의 "키 없음" 경우를 서울숲공원 테스트로 옮긴다 — `"키가 없어 조회하지 못한 곳은 광화문·덕수궁만 조회된다는 사유로 확인 불가를 돌려준다"` (Dec-3)
   - 서울숲공원 → `CrowdResult("서울숲공원", UNAVAILABLE, "서울숲공원", reason="SEOUL_API_KEY 없음 — 키 없이는 광화문·덕수궁만 조회됩니다")`
5. [x] `[REGRESSION]` `tests/test_crowd.py` `test_혼잡도를_받지_못하면_확인_불가와_키가_들어가지_않은_정해진_이유를_돌려준다` — 남은 경우의 사유에 `test-key`가 들어가지 않는다.
6. [x] `[REGRESSION]` 전체 테스트 — `LANGSMITH_TRACING=false uv run pytest -q`와 `uv run ruff check`가 통과한다.

### 4-2. Phase 2

#### 키 안내
7. [x] `.env.example`의 키마다 필수·선택과 비울 때의 동작이 한 줄씩 있다.

### 수동 확인

> 실제 모드, 임시 DB 환경 변수(`AIRANG_DB_PATH`, `AIRANG_CHECKPOINT_PATH`, `AIRANG_RUNS_DIR`, `AIRANG_LLM_DIR`)로 확인한다. 확인 뒤 `git status`로 `fixtures/api` 아래 바뀐 파일을 되돌린다.

#### 서울시 키가 있을 때
- [x] 서울숲공원 출발 추천을 요청하면 서울숲공원의 실시간 혼잡도가 근거 줄에 나오고 추천이 진행된다. 2026-12-16 확인: 혼잡도 보통.
- [x] 광화문·덕수궁 출발 추천을 요청하면 광화문·덕수궁 혼잡도가 나온다. 2026-12-16 확인: 붐빔이라 추천하지 않았다.

#### 서울시 키가 없을 때
- [x] 광화문·덕수궁 출발 추천을 요청하면 sample 키로 조회한 실시간 혼잡도가 판단에 쓰인다. 붐빔이면 추천하지 않는다. 2026-12-16 확인: 붐빔이라 추천하지 않았다. (2026-12-16 수정: 붐빔이면 추천하지 않는 프롬프트 규칙을 반영했다.)
- [x] 서울숲공원 출발 추천을 요청하면 혼잡도가 `확인 불가: SEOUL_API_KEY 없음 — 키 없이는 광화문·덕수궁만 조회됩니다`로 나온다. 추천은 이동 시간과 날씨로 진행된다. (2026-12-16 수정: 혼잡도가 확인 불가여도 추천하는 프롬프트 규칙을 반영했다.)

---

## 5. Prerequisites

- `.env`에 서울 열린데이터광장 일반 인증키가 들어 있다. 2026-12-15에 서울숲공원 조회로 동작을 확인했다.
- "서울시 키가 없을 때" 수동 확인은 셸에서 `SEOUL_API_KEY=` 를 빈 값으로 넘겨 실행한다.
- 수동 확인은 OpenAI 비용이 든다. 한 번에 약 $0.005이고 4건이면 $0.03 안쪽이다.
- "광화문"만 입력하면 "광화문·덕수궁"과 "광화문광장"이 함께 걸려 장소가 정해지지 않는다. 수동 확인 문장에는 "광화문·덕수궁"을 쓴다.

### 배포 전 작업

없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| sample 키 | 서울시 API가 공개한 체험용 키. 장소와 상관없이 광화문·덕수궁만 돌려준다. | `SAMPLE_KEY` |
| 광화문·덕수궁 | `sample` 키로 조회되는 유일한 장소. 장소 코드 POI009. | `SAMPLE_PLACE_CODE` |

---

## 7. Backlog

- 7-1. README에 키 없이 재현하는 방법과 키별로 늘어나는 기능을 적는다. 예시 문장은 "광화문·덕수궁"을 쓴다. — 출처: Scope Out, Dec-4
- 7-2. `runs/` 실행 기록을 모든 작업의 맨 마지막에 새로 만들어 올린다. — 출처: Scope Out, Dec-4
- 7-3. 실제 모드 응답이 git에 올라간 `fixtures/api` 재생용 파일을 덮어쓰지 않게 한다. — 출처: Scope Out, Dec-8
- 7-4. 후보에 없는 장소로 출발 추천을 요청하면 비서가 후보 추가 질문을 먼저 하기도 한다. 2026-12-15 수동 확인에서 키 없이 "광화문·덕수궁" 요청 2번 모두 "광화문"·"덕수궁" 후보 질문으로 갈렸다. README 예시는 광화문·덕수궁을 후보로 먼저 넣고 출발 추천을 요청하는 순서로 쓴다. — 출처: 수동 확인
