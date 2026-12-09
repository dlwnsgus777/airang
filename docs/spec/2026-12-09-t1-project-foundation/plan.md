# T1. 프로젝트 기반

> 이후 작업이 바로 코드를 쓸 수 있도록 `uv` 프로젝트, 폴더 구조, 설정 읽기, pytest를 갖춘다.

---

## 1. Context

### 배경

- 아이랑은 Deep Agents로 만드는 텔레그램 육아 비서다. 전체 계획은 `docs/spec/spec-airang.md`에 있다.
- 저장소는 비어 있다. T1이 만든 구조 위에 T2~T11이 코드를 얹는다.
- 외부 API는 실제 모드와 재생 모드로 돈다. 재생 모드는 저장한 응답을 쓰므로 네이버·서울 키가 없어도 돈다.
- 설정은 `.env`에서 읽는다. `.env`는 `.gitignore`에 있고, `.env.example`은 키 이름만 알린다.

### 외부 제약

- deepagents가 공식 지원하는 Python은 3.11~3.14다. 노트북 기본 Python은 3.15.2다.
- LangSmith는 `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` 환경변수로만 켜진다.
- langchain-google-genai는 인자로 키를 받지 않으면 `GOOGLE_API_KEY` 환경변수를 읽는다.
- pydantic-settings의 `env_file`은 값을 `os.environ`에 넣지 않는다.
- 저장소는 공개다.

### 도메인 불변성

| 불변성 | 위반 시 영향 | 출처 |
|-------|------------|------|
| API 키와 토큰은 어떤 경우에도 커밋되지 않는다. `.env.example`에는 키 이름만 있다. 비밀 값은 비어 있다 | 공개 저장소에서 키가 노출되어 남이 무료 한도를 쓰거나 봇을 가로챈다 | `[문서]` |
| 키가 비어 있어도 설정 읽기는 성공한다. 비어 있는 키는 그 키를 쓰는 순간 어떤 환경변수가 없는지 알리는 오류를 낸다 | 재생 모드와 CLI 테스트를 키 없이 돌릴 수 없어 심사위원 재현이 막힌다 | `[사용자확인]` |
| 실행 한 번마다 모델 호출 상한이 있다. 상한은 1 이상이다 | 같은 도구를 반복 호출해 Gemini 무료 한도를 다 쓴다 | `[문서]` |

### 기존 패턴

없음. 저장소에 코드가 없다.

### 기존 코드의 함정

해당 없음

---

## 2. Scope

- **In**: Python 3.13 고정, `uv` 프로젝트와 의존성 전체 설치, 디렉터리 구조, `.env.example`, `airang/config.py`의 설정 읽기, pytest 실행 환경
- **Out**: SQLite 저장소와 부모별 예약 시각·알림 끔 저장. T2의 범위다 → 7-1
- **Out**: 모델 이름 기본값이 무료 등급 최신 모델인지 확인. 모델을 실제로 부르는 T5에서 확인한다 → 7-2
- **Out**: 린터·포매터 설정. spec에 없는 요구다 → 7-3

---

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|-------|-----|---------|-----|
| 1 | 프로젝트 뼈대: Python 고정, 의존성 설치, 디렉터리 구조, `.env.example` | 4-1 통과, 수동 확인 "프로젝트 뼈대" 통과 | done |
| 2 | 설정 읽기: `airang/config.py` | 4-2 통과 | done |

정비 해당 없음 — 저장소가 비어 있어 모든 파일이 신규다.

### 디렉터리 구조

T1이 만드는 것은 `← T1`로 표시한다. 나머지는 이후 작업이 만들 자리다. 모듈 이름은 spec 4장을 따른다 (Dec-5).

```
airang/                         저장소 루트
├── .python-version             ← T1  3.13 (Dec-1)
├── pyproject.toml              ← T1  의존성, pytest 설정
├── uv.lock                     ← T1  버전 고정 (Dec-2)
├── .env.example                ← T1  키 이름만, 값은 비움
├── .env                        ← T1  각자 만듦, 커밋 안 함
├── README.md
├── airang/                     ← T1  패키지
│   ├── __init__.py             ← T1
│   ├── config.py               ← T1  설정 읽기
│   ├── store.py                      T2  SQLite 저장과 도메인 규칙
│   ├── assistant.py                  T5  create_deep_agent, 판단 기준 프롬프트
│   ├── cli.py                        T6  터미널 실행, 시나리오 재생
│   ├── telegram_bot.py               T7·T8  /start, 메시지, 버튼, 예약 실행
│   └── tools/                  ← T1  비서가 쓰는 도구
│       ├── __init__.py         ← T1
│       ├── profile.py                T2·T5
│       ├── candidates.py             T2·T5
│       ├── memory.py                 T2·T5
│       ├── crowd.py                  T3  혼잡도·예측·날씨
│       ├── blog.py                   T4  네이버 블로그 검색
│       ├── reminder.py               T5·T8  출발 알림
│       └── schedule.py               T9  예약 시각 변경
├── fixtures/                   ← T1  재생용 응답과 시나리오
│   └── .gitkeep                ← T1
├── tests/                      ← T1
│   ├── test_env_example.py     ← T1
│   └── test_config.py          ← T1
└── docs/spec/                        spec과 작업별 계획
```

### Phase 1. 프로젝트 뼈대

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `.python-version` | `uv python pin 3.13`으로 만든다 (Dec-1) |
| `pyproject.toml` | 프로젝트 정보, 의존성, pytest 설정을 둔다 |
| `uv.lock` | `uv add`가 만든다. 커밋해서 버전을 고정한다 (Dec-2) |
| `.env.example` | 키 이름을 값 없이 나열한다 |
| `airang/__init__.py`, `airang/tools/__init__.py` | 빈 파일이다. 폴더를 패키지로 만든다 |
| `fixtures/.gitkeep` | 빈 폴더를 git에 남긴다 |
| `tests/test_env_example.py` | `.env.example`의 키 이름과 빈 값을 확인한다 |

**비즈니스 로직**

- `uv init --app --name airang --no-readme`로 `pyproject.toml`을 만든다. `uv init`이 만드는 `main.py`는 지운다.
- `uv python pin 3.13`을 실행한다. `uv`가 3.13을 받아 이 프로젝트에만 쓴다.
- `pyproject.toml`의 `requires-python`을 `">=3.13,<3.14"`로 고친다.
- `uv add deepagents langchain-google-genai python-telegram-bot httpx pydantic-settings python-dotenv`로 런타임 의존성을 설치한다 (Dec-2).
- `uv add --dev pytest`로 개발 의존성을 설치한다.
- `airang`이 루트 폴더라 pytest가 `import airang`을 찾도록 `pythonpath = ["."]`를 둔다.
- 커밋 전에 `git diff --cached`에 키 문자열이 없는지 확인한다.

**코드 스니핏**

```toml
# pyproject.toml (uv가 만든 내용에 아래를 맞춘다)
[project]
name = "airang"
version = "0.1.0"
requires-python = ">=3.13,<3.14"
dependencies = [
    # uv add가 채운다: deepagents, langchain-google-genai, python-telegram-bot,
    # httpx, pydantic-settings, python-dotenv
]

[dependency-groups]
dev = ["pytest"]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

```dotenv
# .env.example — 값은 비워 둔다. 복사해서 .env를 만들고 값을 채운다.

# Gemini (https://aistudio.google.com/apikey)
GOOGLE_API_KEY=

# LangSmith 실행 기록
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=airang

# 네이버 검색 API (블로그)
NAVER_CLIENT_ID=
NAVER_CLIENT_SECRET=

# 서울 열린데이터광장 (실시간 도시데이터)
SEOUL_API_KEY=

# 텔레그램 봇 (BotFather)
TELEGRAM_BOT_TOKEN=

# 아이랑 실행 설정
AIRANG_MODE=replay
AIRANG_MODEL=gemini-2.5-flash
AIRANG_MAX_MODEL_CALLS=20
```

```python
# tests/test_env_example.py
from pathlib import Path

ENV_EXAMPLE = Path(__file__).parent.parent / ".env.example"

SECRET_KEYS = [
    "GOOGLE_API_KEY",
    "LANGSMITH_API_KEY",
    "NAVER_CLIENT_ID",
    "NAVER_CLIENT_SECRET",
    "SEOUL_API_KEY",
    "TELEGRAM_BOT_TOKEN",
]


def read_env_example() -> dict[str, str]:
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    pairs = [it.split("=", 1) for it in lines if it and not it.startswith("#")]
    return {key.strip(): value.strip() for key, value in pairs}


def test_env_example에는_모든_키_이름이_있고_비밀_값은_비어_있다():
    entries = read_env_example()

    for key in SECRET_KEYS:
        assert key in entries
        assert entries[key] == ""
```

### Phase 2. 설정 읽기

**구현 대상 파일**

| 파일 | 역할 |
|------|------|
| `airang/config.py` | `Settings`, `MissingKeyError`, `load_settings()`, 기본 예약 시각 상수를 둔다 |
| `tests/test_config.py` | 설정 읽기 규칙을 확인한다 |

**비즈니스 로직**

- `load_settings()`는 `load_dotenv()`로 `.env`를 `os.environ`에 올린 뒤 `Settings()`를 만든다 (Dec-6).
- `load_dotenv(override=False)`라 이미 있는 환경변수가 `.env`보다 우선한다.
- 키 필드는 모두 `SecretStr | None`이다. 기본값은 `None`이다 (Dec-3, Dec-8). 키가 없어도 `Settings()`는 성공한다.
- 키를 쓰는 코드는 `settings.require("naver_client_id")`처럼 꺼낸다. 값이 `None`이거나 빈 문자열이면 `MissingKeyError`를 낸다. 오류 문장에는 환경변수 이름(`NAVER_CLIENT_ID`)이 들어간다.
- `mode`는 `AIRANG_MODE`에서 읽는다. `replay` 또는 `real`만 받는다. 기본값은 `replay`다 (Dec-7). 다른 값이면 `ValidationError`가 난다.
- `model`은 `AIRANG_MODEL`에서 읽는다. 기본값은 `gemini-2.5-flash`다 (Dec-10).
- `max_model_calls`는 `AIRANG_MAX_MODEL_CALLS`에서 읽는다. 기본값은 20이다. 1 이상만 받는다 (Dec-9). 0 이하면 `ValidationError`가 난다.
- 기본 예약 시각은 상수로 둔다. 수요일 20:00 탐색, 토요일 08:00 추천이다. 부모별 시각은 T2가 저장한다 (Dec-11).
- LangSmith 키는 `Settings`에 두지 않는다. LangSmith가 환경변수를 직접 읽기 때문이다.

**코드 스니핏**

```python
# airang/config.py
from datetime import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 기본 예약 시각. 요일은 월요일=0 (datetime.weekday 기준)
DEFAULT_SEARCH_WEEKDAY = 2  # 수요일
DEFAULT_SEARCH_TIME = time(20, 0)
DEFAULT_RECOMMEND_WEEKDAY = 5  # 토요일
DEFAULT_RECOMMEND_TIME = time(8, 0)


class MissingKeyError(RuntimeError):
    """쓰려는 키가 .env에 없을 때 난다."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    google_api_key: SecretStr | None = None
    naver_client_id: SecretStr | None = None
    naver_client_secret: SecretStr | None = None
    seoul_api_key: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None

    mode: Literal["replay", "real"] = Field("replay", validation_alias="AIRANG_MODE")
    model: str = Field("gemini-2.5-flash", validation_alias="AIRANG_MODEL")
    max_model_calls: int = Field(20, ge=1, validation_alias="AIRANG_MAX_MODEL_CALLS")

    def require(self, field: str) -> str:
        value: SecretStr | None = getattr(self, field)
        # 키가 비어 있으면 쓰는 순간 어떤 환경변수가 없는지 알린다
        if value is None or not value.get_secret_value():
            raise MissingKeyError(f"{field.upper()} 값이 비어 있습니다. .env에 넣어 주세요.")
        return value.get_secret_value()


def load_settings(env_file: Path = Path(".env")) -> Settings:
    # LangSmith와 langchain-google-genai가 읽도록 .env를 환경변수로 올린다
    load_dotenv(env_file, override=False)
    return Settings()
```

```python
# tests/test_config.py (모양만. 각 테스트는 monkeypatch로 환경변수를 비우고 시작한다)
def test_키가_하나도_없어도_재생_모드로_설정을_읽는다(monkeypatch, tmp_path): ...
def test_비어_있는_키를_쓰려고_하면_어떤_환경변수가_없는지_알려_준다(monkeypatch, tmp_path): ...
def test_설정을_출력해도_키_문자열이_보이지_않는다(monkeypatch, tmp_path): ...
def test_실행_모드는_replay와_real만_받는다(monkeypatch, tmp_path): ...
def test_모델_호출_상한은_1_이상이다(monkeypatch, tmp_path): ...
def test_env_파일의_값이_환경변수로_올라가고_이미_있는_환경변수가_우선한다(monkeypatch, tmp_path): ...
```

---

## 4. Verification

> 테스트 함수 이름은 한글 도메인 규칙 문장이다. 실행은 `uv run pytest`다.

### 4-1. Phase 1

#### 키 이름 안내
1. [x] `[NEW]` `tests/test_env_example.py` — `"env.example에는 모든 키 이름이 있고 비밀 값은 비어 있다"`

### 4-2. Phase 2

#### 키가 없을 때
2. [x] `[NEW]` `tests/test_config.py` — `"키가 하나도 없어도 재생 모드로 설정을 읽는다"`
3. [x] `[NEW]` `tests/test_config.py` — `"비어 있는 키를 쓰려고 하면 어떤 환경변수가 없는지 알려 준다"`
   - `NAVER_CLIENT_ID` 없음 → `MissingKeyError`, 문장에 `NAVER_CLIENT_ID`
   - `NAVER_CLIENT_ID=` (빈 문자열) → `MissingKeyError`
   - `NAVER_CLIENT_ID=abc` → `"abc"` 반환

#### 키 보호
4. [x] `[NEW]` `tests/test_config.py` — `"설정을 출력해도 키 문자열이 보이지 않는다"`
   - `GOOGLE_API_KEY=secret-value`일 때 `repr(settings)`와 `str(settings)`에 `secret-value`가 없다

#### 실행 설정
5. [x] `[NEW]` `tests/test_config.py` — `"실행 모드는 replay와 real만 받는다"`
   - 값 없음 → `replay`
   - `real` → `real`
   - `live` → `ValidationError`
6. [x] `[NEW]` `tests/test_config.py` — `"모델 호출 상한은 1 이상이다"`
   - 값 없음 → 20
   - `0` → `ValidationError`
   - `1` → 1

#### 환경변수 올리기
7. [x] `[NEW]` `tests/test_config.py` — `"env 파일의 값이 환경변수로 올라가고 이미 있는 환경변수가 우선한다"`
   - 임시 `.env`에 `LANGSMITH_PROJECT=from-file`만 있음 → `load_settings()` 뒤 `os.environ["LANGSMITH_PROJECT"] == "from-file"`
   - 환경변수 `AIRANG_MODE=real`, 임시 `.env`에 `AIRANG_MODE=replay` → `settings.mode == "real"`

### 수동 확인

> T1 작업을 마친 직후, 노트북 터미널에서 저장소 루트 기준으로 확인한다.

#### 프로젝트 뼈대
- [x] `uv run python --version`을 실행하면 `Python 3.13.x`가 나온다
- [x] `uv run python -c "import deepagents, langchain_google_genai, telegram, httpx, pydantic_settings"`를 실행하면 오류 없이 끝난다
- [x] `uv run pytest`를 실행하면 4-1, 4-2의 테스트 7개가 모두 통과한다
- [x] `git status`에 `.env`가 나오지 않는다
- [x] 커밋할 파일 전체에서 `.env`의 실제 키 문자열을 검색하면 결과가 없다

---

## 5. Prerequisites

- `uv`가 설치되어 있다. 노트북에는 0.10.0이 있다.
- Python 3.13과 의존성을 받을 인터넷 연결이 있다.
- T1의 테스트와 수동 확인에는 실제 API 키가 필요 없다.
- 커밋은 저장소 로컬 설정인 dlwnsgus777 계정으로 한다.

### 배포 전 작업

없음. 배포하지 않는다.

---

## 6. Glossary

| 용어 | 뜻 | 코드 이름 |
|-----|----|---------|
| 재생 모드 | 저장한 외부 API 응답을 쓰는 실행 모드 | `Settings.mode == "replay"` |
| 실제 모드 | 외부 API를 실제로 부르고 응답을 저장하는 실행 모드 | `Settings.mode == "real"` |
| 모델 호출 상한 | 실행 한 번에 비서가 모델을 부를 수 있는 최대 횟수 | `Settings.max_model_calls` |
| 키를 쓰는 순간 | 도구나 비서가 키 값을 꺼내는 시점 | `Settings.require()` |

---

## 7. Backlog

- 7-1. 부모별 예약 시각과 알림 끔 상태를 SQLite에 저장한다. 기본값은 `config.py`의 상수를 쓴다 — 출처: Scope Out (T2)
- 7-2. `AIRANG_MODEL` 기본값 `gemini-2.5-flash`가 무료 등급에서 쓸 수 있는 최신 모델인지 확인하고 필요하면 바꾼다 — 출처: Scope Out (T5)
- 7-3. 린터·포매터(ruff) 설정이 필요한지 정한다 — 출처: Scope Out
- 7-4. `docs/spec/spec-airang.md`와 이 계획 폴더를 T1 커밋 전에 먼저 커밋할지 정한다 — 출처: 자체 검증
