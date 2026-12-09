# Decisions

### Dec-1. Python 버전을 3.13으로 고정
- 영향도: foundation · 출처: ai-suggested
- 문제 — 노트북 기본 Python은 3.15.2인데, deepagents가 공식 지원한다고 밝힌 버전은 3.14까지다.
- 옵션
  - (A) `uv`로 3.13을 받아 이 프로젝트에만 고정(`.python-version`, `requires-python = ">=3.13,<3.14"`)
  - (B) 노트북의 3.15를 그대로 사용
- 선택 — A
- 근거 — LangChain 쪽 패키지가 가장 많이 확인된 버전이라 설치·실행 중 깨질 위험이 가장 적다.
- 연관 설계 — `pyproject.toml`, `.python-version` · plan.md Phase 1

### Dec-2. 모든 런타임 의존성을 T1에서 설치
- 영향도: significant · 출처: ai-suggested
- 문제 — deepagents, langchain-google-genai, python-telegram-bot, httpx를 언제 설치할지 정해야 했다.
- 옵션
  - (A) T1에서 전부 설치하고 `uv.lock`으로 고정
  - (B) T1에는 pytest와 설정 읽기만 두고, 나머지는 쓰는 작업에서 추가
- 선택 — A
- 근거 — 버전 충돌을 첫날 발견할 수 있고, spec 리스크의 "라이브러리 버전" 항목을 T1에서 정리한다.
- 연관 설계 — Dec-1(설치 대상 Python) · `pyproject.toml`, `uv.lock` · plan.md Phase 1

### Dec-3. 키가 비어 있으면 그 키를 쓸 때 오류
- 영향도: significant · 출처: ai-suggested
- 문제 — 재생 모드에서는 네이버·서울 키가 없어도 돌아가야 하므로, 키가 비어 있을 때 언제 오류를 낼지 정해야 했다.
- 옵션
  - (A) 설정 읽기는 항상 성공하고, 그 키를 실제로 쓰는 순간 어떤 환경변수가 없는지 알려 주는 오류
  - (B) 시작할 때 모든 키를 검사해 하나라도 없으면 멈춤
- 선택 — A
- 근거 — 재생 모드와 CLI 테스트를 키 없이 돌릴 수 있다.
- 연관 설계 — Dec-8(키 타입) · `airang/config.py`의 `Settings.require()` · T3·T4·T5·T7 도구 · plan.md Phase 2 스니핏

### Dec-4. 설정은 pydantic-settings로 읽음
- 영향도: significant · 출처: ai-suggested
- 문제 — `.env`와 환경변수를 어떤 방식으로 설정 객체로 만들지 정해야 했다.
- 옵션
  - (A) `python-dotenv`와 `dataclass`
  - (B) `pydantic-settings`
- 선택 — B
- 근거 — LangChain이 이미 pydantic에 의존하고 T3·T4의 도구 입력 정의에도 pydantic을 쓰므로, 설정에서 먼저 익히면 그대로 이어진다.
- 연관 설계 — Dec-3, Dec-6, Dec-8 · `airang/config.py` · plan.md Phase 2

### Dec-5. 루트에 airang 패키지를 두는 폴더 구조
- 영향도: foundation · 출처: ai-selected
- 문제 — 패키지를 `src/airang/` 아래에 둘지 루트의 `airang/`에 둘지 정해야 했다.
- 옵션
  - (A) 루트에 `airang/`, `tests/`, `fixtures/`
  - (B) `src/airang/` 레이아웃
- 선택 — A
- 근거 — spec 4장의 모듈 경로(`airang/config.py` 등)와 같고, 배포할 패키지가 아니라 src 레이아웃의 이점이 없다.
- 연관 설계 — 모든 이후 작업의 파일 경로 · plan.md 3 디렉터리 구조, Phase 1

### Dec-6. .env를 환경변수로 올린 뒤 Settings가 읽음
- 영향도: significant · 출처: ai-selected
- 문제 — pydantic-settings의 `env_file`은 값을 `os.environ`에 넣지 않는다. 그래서 환경변수를 직접 읽는 LangSmith(`LANGSMITH_*`)와 langchain-google-genai(`GOOGLE_API_KEY`)가 `.env` 값을 보지 못한다.
- 옵션
  - (A) `load_dotenv()`로 `.env`를 `os.environ`에 올리고, `Settings`는 환경변수만 읽음
  - (B) `env_file`로 읽고, 필요한 키를 라이브러리마다 인자로 넘김
- 선택 — A
- 근거 — LangSmith 기록은 환경변수로만 켜지므로, 한 곳에서 올려 두면 모든 라이브러리가 같은 값을 본다.
- 연관 설계 — Dec-4 · `airang/config.py`의 `load_settings()` · plan.md Phase 2 스니핏

### Dec-7. 실행 모드 기본값은 재생 모드
- 영향도: significant · 출처: ai-selected
- 문제 — `AIRANG_MODE`(`replay` 또는 `real`)가 비어 있을 때 어느 모드로 돌지 정해야 했다.
- 옵션
  - (A) `replay`
  - (B) `real`
- 선택 — A
- 근거 — 심사위원 재현과 개발 중 실행이 외부 API 키나 호출 없이 바로 돌아간다.
- 연관 설계 — T3·T4 도구의 저장·재생 · plan.md Phase 2

### Dec-8. 키 필드는 SecretStr
- 영향도: local · 출처: ai-selected
- 문제 — 설정 객체를 출력하거나 기록할 때 키 문자열이 그대로 찍힐 수 있다.
- 옵션
  - (A) `SecretStr`
  - (B) `str`
- 선택 — A
- 근거 — 공개 저장소, LangSmith 기록, 로그에 키가 찍히지 않는다.
- 연관 설계 — Dec-3 · `airang/config.py` · plan.md Phase 2 스니핏

### Dec-9. 모델 호출 상한 기본값 20
- 영향도: local · 출처: ai-selected
- 문제 — spec 불변성에 따라 실행 한 번마다 모델 호출 상한이 필요하고, 그 기본값과 허용 범위를 정해야 했다.
- 옵션
  - (A) `AIRANG_MAX_MODEL_CALLS` 기본 20, 1 이상만 허용
  - (B) 기본값 없이 반드시 설정
- 선택 — A
- 근거 — 토요일 추천은 후보 수만큼 도구를 부르므로 여유를 두되, 무료 한도를 한 번에 쓰지 않는 값이다. T10에서 LangSmith 기록을 보고 조정한다.
- 연관 설계 — T5 비서 생성 · plan.md Phase 2

### Dec-10. 모델 이름 기본값 gemini-2.5-flash
- 영향도: local · 출처: ai-selected
- 문제 — `AIRANG_MODEL`이 비어 있을 때 쓸 모델 이름이 필요했다.
- 옵션
  - (A) `gemini-2.5-flash`를 기본값으로 두고 T5에서 무료 등급 최신 모델을 다시 확인
  - (B) 기본값 없이 반드시 설정
- 선택 — A
- 근거 — 무료 등급으로 알려진 모델이고, 바꿀 때는 설정 한 줄이다.
- 연관 설계 — T5 비서 생성 · plan.md Phase 2, Backlog

### Dec-11. 설정에는 기본 예약 시각만 둠
- 영향도: local · 출처: ai-selected
- 문제 — 예약 시각은 부모마다 바뀌고 알림 끔 상태도 있으므로, 어디에 둘지 정해야 했다.
- 옵션
  - (A) 설정에는 기본값(수 20:00 탐색, 토 08:00 추천)만 두고, 부모별 시각과 알림 끔은 T2에서 SQLite에 저장
  - (B) 설정 파일에 부모별 시각까지 저장
- 선택 — A
- 근거 — 부모가 대화로 바꾼 값은 실행 중에 바뀌는 데이터라 저장소에 있어야 한다.
- 연관 설계 — T2 저장소, T9 예약 시각 변경 · plan.md Phase 2
