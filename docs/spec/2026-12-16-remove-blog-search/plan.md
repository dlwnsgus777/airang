# 네이버 블로그 검색 빼기와 혼잡도 질문 답하기

## 1. Context

### 의도
- 네이버 블로그 검색과 수요일 탐색을 뺀다.
- 부모가 "지금 서울숲 가려는데 사람 많을까?"라고 물으면 도착 시각 혼잡도로 답한다.
- 서울 밖 장소는 "아직 서울 주요 장소 121곳만 혼잡도를 볼 수 있어요"라고 답한다.

### 배경
- 약관 때문에 블로그 결과를 태그째 보여 줘야 해서 장소를 알아보기 어렵다(2026-12-16 직접 확인).
- 비서는 블로그 결과를 볼 수 없어 추천에 쓰이지 않는다.
- 심사위원은 네이버 키가 없다.

### 외부 제약
- 혼잡도는 서울시 실시간 도시데이터 121곳만 된다(`fixtures/seoul_places.csv`). 목록에 좌표가 없다.
- 프롬프트·도구 목록은 모델 입력이다. 재생 장면은 제출 직전 재녹화 때 다시 맞춘다.

### 도메인 불변성
- 서울 밖 장소의 혼잡도를 서울 지점 값으로 답하지 않는다. 답하면 부모가 잘못 믿는다. `[사용자확인]`
- 혼잡도는 `check_crowd`가 돌려준 값만 쓴다(기존 규칙). `[문서]`
- 후보 질문 만료와 [이번엔 패스] 기한은 지금처럼 다음 탐색 예정 시각이다(Dec-3). `[코드추론]`

### 기존 코드의 함정
#### 함정 1.
현재 코드: `airang/skills/crowd-lookup/SKILL.md` 첫 규칙
왜 문제인가: 목록에 없는 장소면 서울 밖이어도 가장 가까운 서울 지점으로 대신 조회한다.
→ 신규는: 서울 밖이면 대신 조회하지 않고 조회 범위를 알린다.
기존 코드: 이번에 고친다(Dec-4).

## 2. Scope
- In: 블로그 도구·화면·스킬·키 설정·`BLOG_NOTICE` 삭제, 수요일 탐색 실행 삭제, 혼잡도 질문 규칙, 시작 화면 예시.
- Out: `Schedule.search_*` 필드 이름 정리. 기한 계산에 아직 쓰인다. → 7-1

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 블로그 검색 빼기 | 4-1, 4-2 통과 | done |
| 2 | 수요일 탐색 실행 빼기 | 4-3, 4-4 통과 | done |
| 3 | 혼잡도 질문 답하기 | 4-5, 4-6, 4-7 통과 | done |

정비 해당 없음 — 기능을 빼고 스킬 문장을 더한다.

### Phase 1. 블로그 검색 빼기 (Dec-1)

| 파일 | 바꿀 것 |
|---|---|
| `airang/tools/blog.py` | 지운다 |
| `airang/assistant/read_tools.py` | `search_blog_posts`, `_with_ages` 삭제 |
| `airang/assistant/tools.py` | `BLOG_NOTICE`, `ToolLog.blog`, `TOOL_ORDER`의 `search_blog_posts` 삭제 |
| `airang/assistant/runner.py` | `StepResult.blog_results` 삭제 |
| `airang/chat.py`, `airang/cli.py` | 블로그 상자 출력 삭제 |
| `airang/chat_screen.py` | 도구 이름표 삭제 |
| `airang/config.py`, `.env.example` | 네이버 키 삭제 |
| `airang/skills/blog-search/` | 지운다 |

### Phase 2. 수요일 탐색 실행 빼기 (Dec-2, Dec-3)

| 파일 | 바꿀 것 |
|---|---|
| `airang/assistant/runner.py` | `SEARCH_MESSAGE`, `scheduled("search")` 분기 삭제 |
| `airang/domain.py` | 예약 실행 목록에서 `"search"` 삭제. `next_search_at`은 남긴다 |
| `airang/assistant/approvals.py` | 정기 탐색 후보 막기(`SEARCH_NO_CANDIDATE`, `ask_candidates`) 삭제 |
| `airang/cli.py`, `airang/chat.py`, `airang/chat_screen.py`, `airang/scenario.py` | `run search`, `/run search` 삭제 |

### Phase 3. 혼잡도 질문 답하기 (Dec-4, Dec-5)

| 파일 | 바꿀 것 |
|---|---|
| `airang/skills/crowd-lookup/SKILL.md` | 아래 두 규칙을 더하고 설명에 "사람 많을까" 질문을 넣는다 |
| `airang/chat_screen.py` | 시작 화면 예시 "수원에 아이랑 갈만한 곳 찾아줘" → "서울숲 지금 가면 사람 많을까?" |
| `airang/chat_screen.py` | 예시 아래에 참고 줄 "혼잡도는 서울 주요 장소 121곳만 볼 수 있어요"를 넣는다 |

스킬에 더할 문장
- 부모가 "지금 가려는데 사람 많을까?"처럼 물으면 사는 곳에서 이동 시간을 더한 도착 시각으로 check_crowd를 조회해 답한다.
- 그 장소가 서울 밖이면 가까운 지점을 고르지 않고 "아직 서울 주요 장소 121곳만 혼잡도를 볼 수 있어요"라고 답한다.
- 기존 가까운 지점 규칙 앞에 "서울 안 장소인데"를 붙인다.

## 4. Verification

### Phase 1
- [x] 4-1. 블로그 관련 코드·스킬·키 설정이 남지 않는다(`grep -ri "blog\|naver" airang .env.example` 결과 없음).
- [x] 4-2. [REGRESSION] 남은 테스트가 모두 통과한다. 블로그 기능 테스트는 지운다(아래 목록).

### Phase 2
- [x] 4-3. [NEW] 수요일 탐색 시각이 지나도 돌 차례인 예약 실행이 없다.
- [x] 4-4. [REGRESSION] 후보 질문은 다음 탐색 예정 시각에 만료되고, [이번엔 패스] 기한도 그대로다.

### Phase 3
- [x] 4-5. [NEW] 혼잡도 스킬에 도착 시각 조회 규칙과 서울 밖 안내 문장이 있다.
- [x] 4-6. [NEW] 시작 화면 예시에 혼잡도 질문이 있고, 서울 121곳만 조회된다는 참고 줄이 있다.
- [x] 4-7. 수동 확인(실제 모드)
  - "지금 서울숲공원 가려는데 사람 많을까?" → 도착 시각 혼잡도로 답한다.
  - "지금 인천 송도센트럴파크 가려는데 사람 많을까?" → "아직 서울 주요 장소 121곳만 혼잡도를 볼 수 있어요"로 답하고 서울 지점을 대신 조회하지 않는다.
  - 기준 장면 s2~s6이 전처럼 동작한다.
  - 2026-12-16 18:21 확인: s2·s3는 "오늘 15시"가 이미 지난 시각이라 비서가 다른 시각을 물었다. 출발 추천까지는 가지 않아 이번에 확인하지 못했다. s4·s5·s6는 전과 같이 동작했다.

### 지우는 테스트 (블로그·수요일 탐색 기능 전용)
- `tests/test_blog.py` 전체(16개)
- `tests/test_assistant_tools.py`: 블로그 검색 도구 4개
- `tests/test_runner.py`: 블로그 결과 5개, 수요일 탐색 지시 1개, 정기 탐색 후보 막기 2개
- `tests/test_chat.py`: 블로그 결과 보이기 1개
- `tests/test_cli.py`: 블로그 결과 보이기 1개
- `tests/test_agent.py`: 블로그 스킬 문장 2개

바꾸는 테스트: 읽기 도구 수, 예약 실행 목록, 스킬 수, 비 규칙(블로그 부분), 스킬 설명, 시나리오 `run` 값, 블로그 없는 대화 화면.

## 5. Prerequisites
- `.env`에 `OPENAI_API_KEY`가 있다.

## 6. Glossary
없음

## 7. Backlog
- 7-1. `Schedule.search_*`와 `next_search_at`을 후보 질문 기한 이름으로 정리 — 출처: Dec-3
- 7-2. README 참고사항에 "혼잡도는 서울 주요 장소 121곳만 볼 수 있다"를 적는다. README는 제출 직전 작업에서 쓴다 — 출처: 사용자 요청(2026-12-16)
