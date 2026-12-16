# 시스템 프롬프트 구조화와 스킬 분리

## 1. Context

### 의도
시스템 프롬프트를 주제별 제목과 항목으로 묶어 규칙을 찾기 쉽게 한다.
가끔 쓰는 규칙은 Deep Agents 스킬로 나눠, 비서가 필요할 때만 읽게 한다.

### 배경
`SYSTEM_PROMPT`는 39줄 문장 나열이다. 규칙을 고칠 때마다 어디에 넣을지, 비슷한 규칙이 이미 있는지 찾기 어렵다.

### 외부 제약
- 프롬프트는 모델 입력이다. 바꾸면 재생 장면의 녹화 응답이 맞지 않는다. 재녹화는 제출 직전에 한 번 한다.
- 실제 모드 확인은 OpenAI 비용이 든다.

### 도메인 불변성
- 규칙 문장은 한 글자도 바뀌지 않는다. 바뀌면 지금까지 확인한 판단이 달라질 수 있다. `[사용자확인]`
- 규칙은 빠지거나 늘지 않는다. 빠지면 그 규칙이 막던 행동이 다시 나온다. `[코드추론]`
- 매 턴 지켜야 하는 규칙은 시스템 프롬프트에 둔다. 스킬에 두면 비서가 읽지 않은 턴에 빠진다. `[사용자확인]`
- 비서는 스킬 파일을 고치거나 지울 수 없다. 고치면 다음 실행의 규칙이 바뀐다. `[코드추론]`

### 기존 코드의 함정
해당 없음

## 2. Scope
- In: `SYSTEM_PROMPT`에 제목과 항목 표시를 붙이고 같은 주제끼리 순서를 모은다.
- In: 알림장, 블로그 검색, 가까운 지점 혼잡도 규칙을 스킬 세 개로 나눈다(Dec-5).
- Out: 스킬을 읽어야 도구가 열리는 기능. 감싼 모델에서 동작이 확인되지 않았다. → 7-4
- Out: 재생 장면 재녹화. 제출 직전에 한 번 한다. → 7-2

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 프롬프트를 제목과 항목으로 묶는다 | 4-1, 4-2, 4-3 통과 | done |
| 2 | 상황별 규칙을 스킬 세 개로 나눈다 | 4-4, 4-5, 4-6, 4-7 통과 | done |

정비 해당 없음 — 문자열 상수 하나를 바꾸는 일이다.

### Phase 1. 프롬프트를 제목과 항목으로 묶는다

구현 대상 파일

| 파일 | 바꿀 것 |
|---|---|
| `airang/assistant/prompt.py` | `SYSTEM_PROMPT`를 아래 묶음으로 다시 배열한다 |

비즈니스 로직
- 첫 줄(비서 소개)은 제목 없이 맨 앞에 둔다.
- 나머지 줄은 `## 제목` 아래 `- ` 항목으로 옮긴다. 원래 한 줄이 항목 하나다(Dec-2).
- 묶음: 기본 원칙, 행동, 블로그 검색, 추천 판단, 날씨, 혼잡도, 출발 추천 묻기, 후보, 기억과 프로필, 일정 알림과 알림장.
- 마지막 줄(Judgement 형식)은 기본 원칙에 둔다.

### Phase 2. 상황별 규칙을 스킬 세 개로 나눈다

구현 대상 파일

| 파일 | 바꿀 것 |
|---|---|
| `airang/skills/notice/SKILL.md` | "일정 알림과 알림장" 6줄을 옮긴다 |
| `airang/skills/blog-search/SKILL.md` | "블로그 검색" 2줄을 옮긴다 |
| `airang/skills/crowd-lookup/SKILL.md` | 혼잡도의 가까운 지점 다시 조회, 조회 가능한 곳 안내 2줄을 옮긴다 |
| `airang/assistant/prompt.py` | 옮긴 줄을 빼고, 기본 원칙에 스킬을 먼저 읽으라는 한 줄을 더한다 |
| `airang/assistant/agent.py` | `build_agent`에 `skills`, `backend`, `permissions`를 넘긴다 |

비즈니스 로직
- 스킬 파일 앞머리에 `name`(폴더 이름)과 `description`(쓸 때)을 적는다. 본문은 옮긴 줄을 그대로 둔다.
- 백엔드는 `CompositeBackend(default=StateBackend(), routes={"/skills/": FilesystemBackend(root_dir=airang/skills, virtual_mode=True)})`다(Dec-6).
- `permissions`는 `/skills/**` 쓰기를 거부한다.
- 도구 목록은 바꾸지 않는다(Dec-7).

코드 스니핏
```python
SKILLS_DIR = Path(__file__).parent.parent / "skills"


def build_agent(model, deps, now, log, *, checkpointer=None, approval=False):
    ...
    backend = CompositeBackend(default=StateBackend(),
                               routes={"/skills/": FilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)})
    return create_deep_agent(
        ...,
        skills=["/skills/"],
        backend=backend,
        permissions=[FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")],
    )
```

## 4. Verification

### Phase 1
#### 프롬프트 문장
- [x] 4-1. [REGRESSION] 프롬프트 문구 테스트(`tests/test_agent.py`)가 모두 통과한다.
- [x] 4-2. 원래 39줄의 문장이 모두 새 프롬프트에 그대로 들어 있다. 새 프롬프트에서 제목과 `- `를 빼면 원래 줄과 같은 줄 집합이 된다.

#### 실제 모드 장면
- [x] 4-3. 기준 장면 s1~s6(블로그, 비 오는 날 직접 요청, 비 오는 날 먼저 추천, 토요일 추천, 알림장, 다시 보지 않기)을 실제 모드로 돌려 구조화 전 결과와 같은 행동이 나온다.

### Phase 2
#### 스킬 연결
- [x] 4-4. [REGRESSION] 옮긴 문장을 확인하던 테스트가 그 스킬 파일에서 같은 문장을 찾는다(Dec-8).
- [x] 4-5. [NEW] 비서는 `read_file`로 `/skills/notice/SKILL.md`를 읽을 수 있고, `write_file`로 고치려 하면 거부되어 디스크 파일이 그대로다.
- [x] 4-6. [NEW] 비서에게 가는 시스템 메시지에 스킬 세 개의 이름이 들어 있다.

#### 실제 모드 장면
- [x] 4-7. 기준 장면 s1~s6을 다시 돌려 같은 행동이 나온다. 블로그 장면은 `blog-search`, 알림장 장면은 `notice`를 읽는다. 2026-12-16 결과: 블로그 장면은 `blog-search`, 알림장 장면은 `notice`, 혼잡도 질문("어린이대공원 오늘 15시 혼잡도 어때?")은 `crowd-lookup`을 읽었다. 추천 장면은 스킬을 읽지 않았고 토큰 수는 구조화 전과 비슷했다(16,741~17,866). 비 오는 날 먼저 추천은 국립중앙박물관 예측이 붐빔에서 약간 붐빔으로 바뀌어 보류 대신 그 점을 적어 추천했다. 블로그 장면의 후보 질문은 2번 중 1번 나왔다.

- [x] 4-8. [NEW] 블로그를 보여 준 뒤에는 후보를 묻지 않고 가 보고 싶은 곳을 말해 달라고 한다(Dec-9). 2026-12-16 실제 모드 3번 모두 후보를 묻지 않았다.

### 수동 확인
4-3이 수동 확인이다. 2026-12-16 결과: 6개 장면 모두 구조화 전과 같은 행동이 나왔다(블로그 상자와 후보 질문, 비 오는 날 직접 요청은 카드와 우산 문장, 먼저 추천은 보류, 토요일 2곳 카드, 알림장은 누구 일정인지 질문, 다시 보지 않기 뒤 제외). 날씨는 돌리는 시각의 실제 값이라 비 장면은 그때 강수확률에 따라 달라질 수 있다.

## 5. Prerequisites
- `.env`에 `OPENAI_API_KEY`가 있다.

## 6. Glossary
없음

## 7. Backlog
- 7-1. ~~알림장 규칙처럼 가끔 쓰는 규칙을 deepagents 스킬로 나눈다~~ — Phase 2로 옮김(Dec-5)
- 7-2. 재생 장면 모델 응답 재녹화 — 출처: 기존 계획(제출 직전)
- 7-3. 토요일 추천 문장에 "출발 알림을 등록할까요?"가 들어간 적이 있다. 구조화 뒤 같은 장면 3번 중 1번이다. 금지 규칙은 프롬프트에 이미 있다 — 출처: 4-3 확인(2026-12-16)
- 7-4. 스킬을 읽은 뒤에만 그 도구를 여는 기능(`defer_loading`) — 출처: Dec-7
