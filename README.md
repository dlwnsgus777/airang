# 아이랑 (airang)

묻기 전에 먼저 알려 주는 육아 비서.

어린 자녀를 둔 부모 한 사람을 돕습니다. 부모가 정한 시각(기본 토요일 08:00)이 되면 후보마다 도착 시각의 혼잡도와 날씨를 확인하고, 근거와 함께 출발 시각을 먼저 제안합니다. 유치원 준비물도 미리 알려 줍니다(기본 전날 20:00). 바깥에 영향을 주는 일은 부모가 카드에서 승인해야만 합니다. 가족 정보와 거절·요청을 기억해 다음 판단에 반영합니다.

2026 LangChain Personal Agent Hackathon 출품작입니다. LangChain Deep Agents로 만들었습니다.

- 시연 영상(2분 45초): [demo.mp4](submissions/langchain-personal-agent-2026/demo.mp4)
- 실행 기록, 토큰 리포트, 알려진 한계: [submissions/langchain-personal-agent-2026/](submissions/langchain-personal-agent-2026/README.md)
- 재생 장면 13개의 통과율: [docs/scenario-report.md](docs/scenario-report.md)

## 하는 일

| 상황 | 비서가 하는 일 |
|---|---|
| 추천 시각(기본 토요일 08:00) | 후보마다 혼잡도(서울시 실시간 도시데이터)와 날씨(Open-Meteo)를 보고 출발 알림을 제안합니다. 붐비거나 비가 오면 보류합니다. |
| 부모가 [등록] | 출발 시각에 알림을 띄웁니다. [이번엔 패스]를 누른 곳은 알림을 만들지 않습니다. |
| "다음 주말엔 시댁 가요" | 그 주말을 기억하고 추천하지 않습니다. |
| "서울숲 가 보고 싶어" | 후보로 넣을지 묻습니다. 이미 후보면 다시 묻지 않습니다. |
| "매주 금요일마다 낮잠 이불 보내 달래요" | 전날 20:00 알림을 등록할지 묻습니다. 알림 시각을 말하면 그 시각으로 묻습니다. |
| "추천은 금요일 저녁 7시에 해 줘" | 매주 추천 요일과 시각을 바꿉니다(`update_recommend_time`). |
| "서울숲 지금 사람 많아?" | 혼잡도를 조회해 답합니다. |

## Deep Agents에서 쓴 기능

비서는 `airang/assistant/agent.py`의 `create_deep_agent` 하나로 만들어집니다.

| 기능 | 아이랑에서 쓰는 곳 |
|---|---|
| `create_deep_agent` | 모델, 도구 17개, 시스템 프롬프트, 미들웨어를 묶어 비서를 만듭니다. |
| 사람 승인(`HumanInTheLoopMiddleware`) | `propose_candidate`, `schedule_departure`, `schedule_alert`는 실행 직전에 멈추고 카드로 묻습니다. 부모가 고르면 `Command(resume=...)`로 이어서 실행합니다. |
| 체크포인터(LangGraph `SqliteSaver`) | 멈춘 대화를 SQLite에 저장합니다. 프로그램을 껐다 켜도 승인한 뒤 이어서 실행합니다. |
| 스킬(`skills=["/skills/"]`) | 혼잡도 조회법과 알림장 처리법을 `airang/skills/*/SKILL.md`에 둡니다. 비서는 필요할 때만 읽습니다. |
| 파일 백엔드(`CompositeBackend`)와 권한(`FilesystemPermission`) | `/skills/`만 디스크에서 읽고, 나머지 파일 도구는 메모리에 둡니다. 비서는 스킬 폴더에 쓸 수 없습니다. |
| 구조화 출력(`response_format=ToolStrategy(Judgement)`) | 판단을 정해진 형식으로 받습니다. 코드 검사(`review_judgement`)가 그 판단을 한 번 더 확인합니다. |
| 호출 상한(`ModelCallLimitMiddleware`) | 한 번 실행에 모델 호출을 20번까지로 막습니다(`AIRANG_MAX_MODEL_CALLS`). |

## 프롬프트 위치

모델에 들어가는 글은 아래 파일에 있습니다.

| 파일 | 내용 |
|---|---|
| [`airang/assistant/prompt.py`](airang/assistant/prompt.py) | 시스템 프롬프트(`SYSTEM_PROMPT`). 비서의 역할, 추천·보류·침묵 기준, 승인 규칙이 들어 있습니다. |
| [`airang/skills/crowd-lookup/SKILL.md`](airang/skills/crowd-lookup/SKILL.md), [`airang/skills/notice/SKILL.md`](airang/skills/notice/SKILL.md) | 스킬. 혼잡도 조회법과 알림장 처리법이 들어 있고, 비서가 필요할 때만 읽습니다. |
| `airang/assistant/read_tools.py`, `approval_tools.py`, `record_tools.py` | 도구마다 docstring이 모델에 보이는 도구 설명이 됩니다. |
| [`airang/assistant/judgement.py`](airang/assistant/judgement.py) | 판단 형식(`Judgement`). 필드마다 `description`이 모델에 들어갑니다. |
| [`airang/assistant/runner.py`](airang/assistant/runner.py) | 정기 추천 시각에 보내는 메시지(`RECOMMEND_MESSAGE`). |

## 시작하기

macOS에서 확인한 순서입니다. 처음부터 끝까지 따라 하면 됩니다.

### 1. uv 설치

[uv](https://docs.astral.sh/uv/)는 Python과 패키지를 한 번에 설치하는 도구입니다. 이미 있으면 건너뜁니다.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Python 3.13이 없어도 됩니다. 다음 단계에서 uv가 내려받습니다.

### 2. 저장소 받기와 설치

```bash
git clone https://github.com/dlwnsgus777/airang
cd airang
uv sync
```

제출 ZIP으로 받았다면 `git clone` 대신 압축을 풀고 `airang` 폴더에서 `uv sync`를 실행합니다. 압축은 macOS 파인더, Windows 탐색기, 7-Zip으로 풀어 주세요. 한글 파일 이름이 있어서 macOS 터미널의 `unzip` 명령으로 풀면 일부 파일이 풀리지 않습니다.

### 3. 키 없이 돌려 보기 (재생 모드)

녹화한 모델 응답과 저장한 혼잡도·날씨 응답으로 13개 장면을 재생합니다. API 키도 `.env` 파일도 필요 없습니다.

```bash
uv run python -m airang.cli scenario fixtures/scenarios/*/scenario.toml
```

표의 "통과" 열이 모두 `1/1 (100%)`이면 성공입니다. 장면의 입력, 정답 라벨, 저장 응답은 `fixtures/scenarios/<장면>/`에 있습니다. 실행 기록은 `runs/scenarios/` 아래에 남습니다.

재생 모드는 녹화한 장면만 돌릴 수 있습니다. 직접 대화하려면 4단계의 실제 모드가 필요합니다.

### 4. 직접 대화해 보기 (실제 모드)

OpenAI API 키가 필요합니다. 발급하는 곳은 아래 "키 안내"에 있습니다.

1. 설정 파일을 만듭니다.

   ```bash
   cp .env.example .env
   ```

2. `.env`를 열어 두 줄을 바꿉니다.

   ```
   OPENAI_API_KEY=발급받은-키
   AIRANG_MODE=real
   ```

   서울 인증키가 있으면 `SEOUL_API_KEY`에도 넣습니다. 없으면 혼잡도는 광화문·덕수궁만 조회됩니다.

3. 채팅을 켭니다.

   ```bash
   uv run python -m airang.cli chat
   ```

처음 켜면 아이 생년월(예: `2022-03`), 이름, 사는 곳(예: `성동구`), 차 여부(`y`/`n`)를 묻습니다. 그다음은 일반 대화로 말하면 됩니다.

- `서울숲이랑 어린이대공원 가 보고 싶어요` → 후보로 넣을지 묻는 카드가 뜹니다. 스페이스로 고르고 Enter로 확정합니다.
- `광화문·덕수궁 지금 사람 많아요?` → 혼잡도를 조회해 답합니다. 서울 인증키가 없어도 이곳은 조회됩니다.
- `유치원에서 매주 금요일마다 낮잠 이불 보내 달래요` → 전날 20:00 알림을 등록할지 묻습니다.

채팅이 켜져 있는 동안 정기 추천(기본 토요일 08:00)과 출발·준비물 알림이 저절로 뜹니다. `/help`로 명령 목록을 보고, `/quit`로 끝냅니다.

추천 시각이 아닐 때 추천을 보고 싶으면, 후보를 넣어 둔 뒤 `--now`로 채팅 시각을 정합니다. 아래는 기본 추천 시각(토요일 08:00) 1분 전으로 맞추는 예입니다. 08:00이 지나고 30초 안에 추천이 뜹니다.

```bash
uv run python -m airang.cli chat --now '2026-12-19 07:59'
```

가족 정보와 대화 상태는 `airang.db`, `airang-checkpoints.db`에 남습니다. 처음부터 다시 하려면 채팅을 끄고 두 파일을 지웁니다.

### 키 안내

| 키 | 쓰는 기능 | 발급하는 곳 | 없으면 |
|---|---|---|---|
| `OPENAI_API_KEY` | 비서의 모든 판단. 대화 답변, 정기 추천, 후보·출발 알림·준비물 알림을 묻는 카드가 모두 이 모델(`gpt-6-luna`) 호출로 만들어집니다. | [OpenAI API keys](https://platform.openai.com/api-keys) | 재생 모드만 돌아갑니다. |
| `SEOUL_API_KEY` | 혼잡도 조회. 정기 추천의 근거, "지금 사람 많아요?" 같은 질문의 답, 출발 알림에 붙는 지금 혼잡도에 씁니다. | [서울 열린데이터광장](https://data.seoul.go.kr)에 로그인한 뒤 일반 인증키를 신청합니다. 쓰는 데이터는 [서울시 실시간 인구데이터](https://data.seoul.go.kr/dataList/OA-21778/S/1/datasetView.do)입니다. | 광화문·덕수궁만 조회되고, 다른 곳은 혼잡도가 "확인 불가"가 됩니다. |
| `LANGSMITH_API_KEY` | 실행 추적. 모델 호출과 도구 호출을 LangSmith 화면에서 단계별로 봅니다. 쓰려면 `LANGSMITH_TRACING=true`로 바꿉니다. | [LangSmith](https://smith.langchain.com) | `LANGSMITH_TRACING=false`로 둡니다. 실행 기록은 `runs/`에 그대로 남습니다. |

날씨(Open-Meteo)는 키 없이 씁니다.

혼잡도는 서울 주요 장소 121곳만 볼 수 있습니다. 목록은 `fixtures/seoul_places.csv`에 있습니다.

### 막힐 때

| 화면에 나온 말 | 원인 | 할 일 |
|---|---|---|
| `저장된 모델 응답이 없습니다` | 재생 모드로 대화를 시도했습니다. | `.env`에 `OPENAI_API_KEY`를 넣고 `AIRANG_MODE=real`로 바꿉니다. |
| `OPENAI_API_KEY 값이 비어 있습니다` | 실제 모드인데 키가 없습니다. | `.env`의 `OPENAI_API_KEY`를 채웁니다. |
| `LangSmithAuthError`, `401 Unauthorized` | LangSmith 키 없이 `LANGSMITH_TRACING=true`입니다. | `.env`에서 `LANGSMITH_TRACING=false`로 둡니다. |
| 혼잡도가 "확인 불가" | 서울 인증키가 없거나, 121곳 밖의 장소이거나, 예측 범위(지금부터 몇 시간 뒤까지) 밖의 시각입니다. | `SEOUL_API_KEY`를 넣거나 광화문·덕수궁으로 시험합니다. |

## 실행 기록

실행마다 `runs/<시각>-<종류>-<단계>.md`가 남습니다. 입력, 도구 호출과 결과, 모델 판단, 코드 검사로 바뀐 것, 부모에게 물은 질문, 최종 행동, 토큰 수가 들어 있습니다.

## 구조

| 경로 | 내용 |
|---|---|
| `airang/assistant/` | Deep Agents 구성(`agent.py`), 시스템 프롬프트, 도구, 승인, 코드 검사, 실행 기록 |
| `airang/skills/` | 비서가 읽는 스킬: 혼잡도 조회, 알림장 |
| `airang/tools/` | 혼잡도·날씨 조회와 응답 녹화·재생 |
| `airang/domain.py`, `airang/store.py` | 후보·승인·알림·바쁜 주말 규칙과 SQLite 저장 |
| `airang/chat.py`, `airang/chat_screen.py` | 터미널 채팅 |
| `fixtures/scenarios/` | 재생 장면 13개 |
| `tests/` | 테스트(`uv run pytest`) |
| `docs/spec/` | 작업별 계획과 결정 기록 |

## 데이터 출처

- 혼잡도: 서울 열린데이터광장 "서울시 실시간 인구데이터"(OA-21778), 장소 목록(OA-21285). 출처: 서울특별시 공공데이터
- 날씨: [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0, 무료 API는 비상업 용도)
