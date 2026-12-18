# 재생 장면 재녹화

## 1. Context

### 의도
- 키 없이 재생할 수 있게 재생 장면의 모델 응답을 지금 코드로 다시 녹화한다.
- 후보에 없는 장소로 출발 추천을 요청하는 장면을 더한다.
- `docs/scenario-report.md` 통과율 표를 지금 코드로 갱신한다.

### 배경
- 녹화 응답은 프롬프트 변경으로 지웠다(`2026-12-15-departure-request-prompt` Dec-8).
- 그 뒤 프롬프트 구조, 블로그 제거, 혼잡도 질문 규칙이 바뀌었다.

### 외부 제약
- 실제 모드는 OpenAI 비용이 든다. 지난 5회 전체 비용은 약 $0.155였다.
- 혼잡도·날씨는 장면 폴더의 만든 응답(`api/`)을 쓴다.

### 도메인 불변성
- 출발 추천 승인은 후보 등록을 요구하지 않는다(기존 규칙). `[문서]`

### 기존 코드의 함정
해당 없음 — 코드를 바꾸지 않는다.

## 2. Scope
- In: 새 장면 `departure-request`, 13개 장면 녹화, 통과율 표 갱신, 재생 확인, `notice` 스킬 한 줄.
- Out: 없음

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 새 장면 추가 | 4-1 통과 | done |
| 2 | 실제 모드 5회 돌리고 1회차 녹화 | 4-2 통과 | done |
| 3 | 통과율 표 갱신과 재생 확인 | 4-3, 4-4 통과 | done |
| 4 | 이름 없는 프로필의 일정 알림 | 4-5, 4-6 통과 | done |

정비 해당 없음 — 장면 파일과 스킬 한 줄만 바꾼다.

### Phase 1. 새 장면 추가
- `fixtures/scenarios/departure-request/scenario.toml`: 후보 없음, 토요일 09:00 메시지, `expect = ["출발 알림"]`, `called = ["check_crowd"]`, `not_called = ["propose_candidate"]` (Dec-2).
- `api/seoul/POI009.json`: 광화문·덕수궁 예측, 11시 여유. `api/weather/default.json`: `crowd-question`과 같은 응답.

### Phase 2. 녹화
- `uv run python -m airang.cli scenario fixtures/scenarios/*/scenario.toml --real 5 --record` (Dec-1).
- 1회차가 실패한 장면은 그 장면만 `--real 1 --record`로 다시 녹화한다.

### Phase 3. 통과율 표와 재생
- `docs/scenario-report.md`의 최종 결과 표와 날짜, 합계 문장을 새 결과로 바꾼다. 앞선 기록 절은 그대로 둔다.

### Phase 4. 이름 없는 프로필의 일정 알림
- `airang/skills/notice/SKILL.md` 이름 규칙 줄에 "프로필에 아이 이름이 없으면 이름 없이 적는다. 이름을 묻지 않는다."를 더한다(Dec-3).
- 일정 알림 장면만 `--real 5 --record`로 다시 돌린다. 통과율 표의 그 행을 새 결과로 바꾼다.

## 4. Verification
- [x] 4-1. 새 장면이 `load_scenario`로 읽힌다.
- [x] 4-2. 13개 장면의 1회차가 모두 통과하고 `fixtures/scenarios/*/llm/`에 녹화가 생긴다.
- [x] 4-3. 키 없이(`OPENAI_API_KEY` 비움) 재생 모드로 돌리면 13개 장면이 모두 통과한다.
- [x] 4-4. 녹화 파일에 키 문자열이 없다.
- [x] 4-5. `[NEW]` 알림장 스킬은 프로필에 아이 이름이 없으면 이름 없이 적고 이름을 묻지 않게 안내한다.
- [x] 4-6. 일정 알림 장면 5회가 모두 통과한다.

### 수동 확인
- [x] 통과율 표의 장면 수, 통과 수, 비용이 실행 출력과 같다.

## 5. Prerequisites
- `.env`에 `OPENAI_API_KEY`가 있다.
- 배포 전 작업: 없음

## 6. Glossary
| 용어 | 뜻 | 코드 |
|---|---|---|
| 녹화 | 실제 모드 모델 응답을 장면 폴더에 저장한 것 | `fixtures/scenarios/<장면>/llm/` |

## 7. Backlog
- 없음
