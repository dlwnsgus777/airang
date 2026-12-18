# 장소·시각을 준 출발 추천 요청은 혼잡도부터 확인

> 부모가 장소와 도착 시각을 주며 출발 추천을 요청하면, 후보에 없는 장소여도 후보 질문 없이 혼잡도를 확인하고 출발 추천으로 간다.

---

## 1. Context

### 배경

- 비서는 출발 추천 전에 `check_crowd`로 도착 시각의 혼잡도를 확인하고 `schedule_departure`로 부모에게 묻는다.
- 지금 프롬프트에는 후보에 없는 장소로 출발 추천을 요청받았을 때의 규칙이 없다.
- 2026-12-15 실제 모드에서 "오늘 오후 2시에 ○○에 도착하게 출발 시각 추천해 줘"를 4번 요청했다.
- 그중 3번은 비서가 후보 추가 질문(`propose_candidate`)을 먼저 하고 혼잡도를 조회하지 않았다.
- "광화문·덕수궁" 요청은 2번 모두 "광화문"과 "덕수궁" 두 곳으로 나뉘어 후보 질문이 되었다.
- 출발 추천 승인은 후보 등록을 요구하지 않는다. `ApprovalChecker._departure`는 시각 형식, 판단 검사, 지난 출발 시각만 본다.

### 외부 제약

- 재생 모델 `RecordedChatModel`은 저장한 응답마다 입력 digest를 확인한다.
- digest에는 시스템 프롬프트가 들어간다. 프롬프트를 바꾸면 저장한 재생 응답이 모두 맞지 않는다.
- 마감은 2026-12-21 20:00이다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| 부모가 장소와 도착 시각을 주며 출발 추천을 요청하면, 그 장소가 후보에 없어도 후보 추가 질문을 하지 않는다. | 부모가 물은 출발 시각 대신 다른 질문을 받는다. | `[사용자확인]` |
| 출발 추천 전에는 `check_crowd`로 도착 시각 혼잡도를 확인한다. 확인 불가이거나 붐빔이면 추천하지 않는다. | 혼잡도 근거 없이 출발 알림을 등록한다. | `[사용자확인]` |
| "·"로 이어진 장소 이름은 공식 장소 하나로 다룬다. | 공식 이름으로 혼잡도를 조회하지 못하고 엉뚱한 두 곳을 묻는다. | `[사용자확인]` |

### 기존 패턴

- 프롬프트 규칙 확인은 `SYSTEM_PROMPT`에 규칙 문구가 들어 있는지 보는 테스트로 한다 — `tests/test_agent.py`
- 테스트는 `# arrange`·`# act`·`# assert` 주석과 한국어 도메인 문장 이름을 쓴다.

### 기존 코드의 함정

해당 없음

---

## 2. Scope

- **In**: `SYSTEM_PROMPT`에 장소·시각을 준 출발 추천 요청 규칙과 "·" 이름 규칙을 넣는다.
- **In**: 두 규칙이 프롬프트에 있는지 확인하는 테스트를 넣는다.
- **In**: 혼잡도 장소 찾기에서 "·"를 띄어쓰기처럼 무시한다. "광화문 덕수궁"도 "광화문·덕수궁"으로 조회한다.
- **In**: 실제 모드 외부 API 응답을 `runs/api/`에 저장한다. 재생용 `fixtures/api/`를 덮어쓰지 않는다.
- **In**: 녹화한 모델 응답 `fixtures/scenarios/*/llm/`과 `tests/test_scenarios.py`를 지운다. (Dec-8)
- **Out**: 쉼표·`/`로 이어 쓴 이름. 두 곳을 말한 것일 수 있다 → 7-5
- **Out**: 기존 재생 장면 12개 다시 녹화 → 7-1
- **Out**: 새 재생 장면 "후보에 없는 장소로 출발 추천 요청" 추가 → 7-2
- **Out**: `docs/scenario-report.md` 통과율 표 갱신 → 7-3
- **Out**: 머지. 다시 녹화 전까지 재생 장면 테스트 12개가 실패한다 → 7-4

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 출발 추천 요청 규칙과 "·" 이름 규칙을 프롬프트에 넣기 | 4-1 통과 | done |
| 2 | 혼잡도 장소 찾기에서 "·"를 무시하기 | 4-2 통과 | done |
| 3 | 실제 모드 외부 API 응답을 실행 기록 폴더에 저장하기 | 4-3 통과 | done |
| 4 | 녹화한 모델 응답과 재생 장면 테스트 지우기 | 4-4 통과 | done |

정비 해당 없음 — `SYSTEM_PROMPT` 문자열에 규칙 두 줄을 더하면 된다.

### Phase 1. 출발 추천 요청 규칙과 "·" 이름 규칙

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/assistant/prompt.py` | `SYSTEM_PROMPT`의 propose_candidate 규칙 다음 줄에 규칙 두 줄을 넣는다. |
| `tests/test_agent.py` | 두 규칙의 문구가 `SYSTEM_PROMPT`에 있는지 확인하는 테스트를 넣는다. |

**비즈니스 로직**

- 후보에 없는 장소로 출발 추천을 요청받으면 `propose_candidate`를 부르지 않는다. (Dec-1)
- `check_crowd`로 혼잡도를 먼저 확인하고 `schedule_departure`로 묻는다.
- 혼잡도가 "확인 불가"이거나 "붐빔"이면 추천하지 않는다.
- "·"로 이어진 이름은 나누지 않고 공식 이름 그대로 조회한다. (Dec-2)

**코드 스니핏**

```python
후보로 넣을 곳은 propose_candidate로 묻는다. 여러 곳은 한 턴에 함께 부른다.
부모가 장소와 도착 시각을 말하며 출발 추천을 요청하면 그 장소가 후보에 없어도 후보로 묻지 않는다. check_crowd로 혼잡도를 먼저 확인하고 schedule_departure로 묻는다. 혼잡도가 "확인 불가"이거나 "붐빔"이면 추천하지 않는다.
장소 이름이 "·"로 이어져 있으면 장소 하나의 공식 이름이다. 예: 광화문·덕수궁. 나눠서 따로 다루지 않는다.
추천은 schedule_departure로 장소, 도착 시각, 출발 시각, 추천 문장, 근거를 담아 묻는다.
```

### Phase 2. 혼잡도 장소 찾기에서 "·" 무시 (Dec-6)

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/tools/crowd.py` | `match_place`와 `_overlapping`이 이름을 비교할 때 띄어쓰기와 "·"를 함께 지운다. |
| `tests/test_crowd.py` | "·" 자리에 띄어쓰기나 빈칸 없이 쓴 이름을 공식 장소로 찾는지 확인한다. |

**비즈니스 로직**

- 입력 이름과 공식 이름 양쪽에서 띄어쓰기와 "·"를 지운 뒤 비교한다.
- `normalize_place_name`은 바꾸지 않는다. 저장 키로도 쓰이기 때문이다. (Dec-6)
- 쉼표와 `/`는 지우지 않는다.

**코드 스니핏**

```python
def match_place(name: str, places: tuple[Place, ...]) -> Place | None:
    key = _match_key(name)
    exact = next((it for it in places if _match_key(it.name) == key), None)
    ...

def _overlapping(key: str, places: tuple[Place, ...]) -> list[Place]:
    return [it for it in places if key in _match_key(it.name) or _match_key(it.name) in key]

def _match_key(name: str) -> str:
    # 부모는 "광화문·덕수궁"을 "광화문 덕수궁"처럼 띄어 쓰기도 한다
    return normalize_place_name(name).replace("·", "")
```

### Phase 3. 실제 모드 외부 API 응답 저장 위치 (Dec-7)

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/app.py` | `build_app()`이 기본 `Recorder`를 만들 때 실제 모드면 `settings.runs_dir / "api"`를 저장 위치로 준다. |
| `tests/test_cli.py` 또는 새 테스트 파일 | 실제 모드 앱의 외부 API 응답이 실행 기록 폴더에 저장되고 `fixtures/api/`는 그대로인지 확인한다. |

**비즈니스 로직**

- 재생 모드는 지금처럼 `fixtures/api/`를 읽는다.
- 실제 모드는 받은 응답을 `settings.runs_dir / "api" / record`에 저장한다.
- `build_app()`에 `recorder`를 넘기는 시나리오 경로는 바꾸지 않는다.

**코드 스니핏**

```python
def build_app(settings: Settings, callbacks=(), recorder: Recorder | None = None) -> Assistant:
    # 실제 모드 응답이 재생용 fixtures/api를 덮어쓰지 않게 실행 기록 폴더에 둔다
    api_root = settings.runs_dir / "api" if settings.mode == "real" else Path("fixtures/api")
    recorder = recorder or Recorder(settings.mode, httpx.Client(), root=api_root)
    ...
```

### Phase 4. 녹화한 모델 응답과 재생 장면 테스트 지우기 (Dec-8)

- `git rm -r fixtures/scenarios/*/llm`
- `git rm tests/test_scenarios.py`
- 장면별 `api/`와 `scenario.toml`은 남긴다.

---

## 4. Verification

### 4-1. Phase 1

#### 출발 추천 요청 규칙
1. [x] `[NEW]` `tests/test_agent.py` — `"시스템 프롬프트는 장소와 도착 시각을 준 출발 추천 요청을 후보로 묻지 않고 혼잡도부터 확인하게 하고 가운뎃점으로 이어진 이름을 장소 하나로 보게 안내한다"`
   - 확인 문구: `후보에 없어도 후보로 묻지 않는다`, `check_crowd로 혼잡도를 먼저 확인`, `"·"로 이어져 있으면`, `공식 이름`
2. [x] `[REGRESSION]` `tests/test_agent.py`의 다른 프롬프트 문구 테스트 3개가 그대로 통과한다.
3. [x] 전체 테스트 — `tests/test_scenarios.py` 재생 장면 12개만 `ReplayMismatchError`로 실패하고 나머지는 통과한다. `uv run ruff check`가 통과한다. (Dec-3)

### 4-2. Phase 2

#### "·" 대신 띄어 쓴 장소 이름
1. [x] `[NEW]` `tests/test_crowd.py` — `"가운뎃점 대신 띄어 쓰거나 붙여 쓴 이름은 가운뎃점이 든 공식 장소로 조회한다"`
   - `광화문 덕수궁` → 광화문·덕수궁
   - `광화문덕수궁` → 광화문·덕수궁
   - `창덕궁 종묘` → 창덕궁·종묘
2. [x] `[NEW]` `tests/test_crowd.py` — `"쉼표나 빗금으로 이어 쓴 이름은 공식 장소로 조회하지 않는다"`
   - `광화문, 덕수궁` → 없음
   - `광화문/덕수궁` → 없음
3. [x] `[REGRESSION]` `tests/test_crowd.py`의 기존 이름 찾기 테스트가 그대로 통과한다. "광화문"은 여전히 두 곳이 겹쳐 조회하지 않는다.

### 4-3. Phase 3

#### 실제 모드 외부 API 응답 저장 위치
1. [x] `[NEW]` `"실제 모드 앱이 받은 외부 API 응답은 실행 기록 폴더에 저장하고 재생용 응답 폴더는 바꾸지 않는다"`
2. [x] `[NEW]` `"재생 모드 앱은 재생용 응답 폴더의 응답을 읽는다"`

### 4-4. Phase 4

1. [x] `fixtures/scenarios/*/llm/`과 `tests/test_scenarios.py`가 없다. 전체 테스트가 모두 통과한다. `uv run ruff check`가 통과한다.

### 수동 확인

> 실제 모드, 임시 DB 환경 변수(`AIRANG_DB_PATH`, `AIRANG_CHECKPOINT_PATH`, `AIRANG_RUNS_DIR`, `AIRANG_LLM_DIR`)로 확인한다. 확인 뒤 `git status`로 `fixtures/api` 아래 바뀐 파일을 되돌린다.

#### 후보에 없는 장소로 출발 추천 요청
- [x] 서울시 키를 넣고 "오늘 오후 2시에 광화문·덕수궁에 도착하게 출발 시각 추천해 줘"를 보내면, 실행 기록에 `check_crowd`가 "광화문·덕수궁"으로 호출되고 `propose_candidate`는 없다. 출발 추천 질문이 나온다.
- [x] 서울시 키를 빼고 같은 요청을 보내면, `check_crowd`가 "광화문·덕수궁"으로 호출되고 `sample` 키로 혼잡도를 받는다. `propose_candidate`는 없다.

---

## 5. Prerequisites

- `.env`에 OpenAI 키와 서울시 키가 있다.
- 수동 확인은 OpenAI 비용이 든다. 2건에 약 $0.01이다.
- 프로필은 `airang.cli profile --child 2021-03 --region "서울 성동구" --car`로 넣는다. `--child`는 `YYYY-MM` 형식이다.

### 배포 전 작업

없음

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| 출발 추천 요청 | 부모가 장소와 도착 시각을 말하며 출발 시각을 묻는 메시지 | `schedule_departure` |

---

## 7. Backlog

- 7-1. 재생 장면 12개를 실제 모드로 새로 녹화한다(Dec-8로 기존 녹화는 지움). — 출처: Scope Out, Dec-3 해결: `2026-12-17-rerecord-scenes`
- 7-2. 새 재생 장면 "후보에 없는 광화문·덕수궁으로 출발 추천 요청"을 추가한다. `called = ["check_crowd"]`, `not_called = ["propose_candidate"]`로 확인한다. — 출처: Scope Out, Dec-3 해결: `2026-12-17-rerecord-scenes`
- 7-3. `docs/scenario-report.md` 통과율 표를 5번씩 다시 돌려 갱신한다. — 출처: Scope Out, Dec-3 해결: `2026-12-17-rerecord-scenes`
- 7-4. ~~7-1 뒤에 이 브랜치를 머지한다.~~ Dec-8로 지금 머지한다. — 출처: Scope Out, Dec-3, Dec-5
- 7-5. 쉼표·`/`로 이어 쓴 이름을 어떻게 다룰지 정한다. — 출처: Scope Out, Dec-6
