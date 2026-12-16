# CLI 모델 오류 한 줄 알림과 답변의 날씨 숫자 빼기

## 1. Context

### 의도
- CLI에서 모델 호출이 실패하면 오류 기록 대신 한 줄로 알린다.
- 부모가 날씨를 묻지 않은 답변에는 기온·강수확률 숫자를 쓰지 않는다.

### 배경
- 2026-12-16 시간 초과 확인에서 CLI `message`가 오류 기록을 그대로 찍었다. 채팅은 "비서를 부르지 못했습니다"로 알린다.
- 2026-12-16 기준 장면 확인에서 수요일 탐색 답변에 날씨 숫자가 들어갔다.

### 외부 제약
- 프롬프트와 탐색 지시문은 모델 입력이다. 재생 장면 녹화 응답은 제출 직전 재녹화 때 다시 맞춘다.

### 도메인 불변성
- 모델 호출이 실패한 명령은 exit 1로 끝난다. 0으로 끝나면 자동 실행이 성공으로 본다. `[코드추론]`
- 추천 카드는 날씨를 따로 보여 주므로 문장에 숫자를 다시 적지 않는다. `[사용자확인]`

### 기존 코드의 함정
해당 없음

## 2. Scope
- In: CLI `main`의 모델 오류 처리, 시스템 프롬프트 날씨 규칙 한 줄, 탐색 지시문 한 구절.
- Out: 부모가 날씨를 물었을 때 답하는 방식. 지금 동작을 바꾸지 않는다.

## 3. Plan

| Phase | 목표 | 완료 기준 | 상태 |
|---|---|---|---|
| 1 | 오류 요약 함수 공개 | 4-1 통과, 동작 변경 없음 | done |
| 2 | CLI 모델 오류 한 줄 알림 | 4-2, 4-3 통과 | done |
| 3 | 답변의 날씨 숫자 빼기 | 4-4, 4-5 통과 | done |

### Phase 1. 오류 요약 함수 공개 (Dec-2)

| 파일 | 바꿀 것 |
|---|---|
| `airang/chat.py` | `_summary`를 `error_summary`로 이름을 바꾼다 |

### Phase 2. CLI 모델 오류 한 줄 알림 (Dec-1)

| 파일 | 바꿀 것 |
|---|---|
| `airang/cli.py` | `main`에서 `ModelRateLimitError`, `ModelError`를 잡는다 |

비즈니스 로직
- `ModelRateLimitError`는 `RATE_LIMIT_MESSAGE`를 찍고 1을 돌려준다.
- `ModelError`는 "비서를 부르지 못했습니다: {error_summary(error)}"를 찍고 1을 돌려준다.

```python
    except ModelRateLimitError:
        print(RATE_LIMIT_MESSAGE)
        return 1
    except ModelError as error:
        print(f"비서를 부르지 못했습니다: {error_summary(error)}")
        return 1
```

### Phase 3. 답변의 날씨 숫자 빼기 (Dec-3)

| 파일 | 바꿀 것 |
|---|---|
| `airang/assistant/prompt.py` | 날씨에 "부모가 날씨를 묻지 않았으면 답변 문장에 기온과 강수확률 숫자를 쓰지 않는다."를 더한다 |
| `airang/assistant/runner.py` | `SEARCH_MESSAGE`에 "날씨는 검색어를 정하는 데만 쓰고 답변에 적지 마세요."를 더한다 |

## 4. Verification

### Phase 1
- [x] 4-1. [REGRESSION] 채팅의 모델 오류 알림 테스트를 포함한 전체 테스트가 통과한다.

### Phase 2
#### CLI 오류
- [x] 4-2. [NEW] 모델 호출이 실패하면 오류 기록 대신 한 줄로 알리고 1로 끝난다.
  - 한도 초과 → "오늘 모델 사용 한도를 다 썼습니다. 한도가 풀린 뒤 다시 말해 주세요."
  - 시간 초과 → "비서를 부르지 못했습니다: Request timed out."
- [x] 4-3. 수동 확인: 받기만 하고 답하지 않는 가짜 서버로 `message`를 보내면 "비서를 부르지 못했습니다: Request timed out."과 `exit=1`이 나온다. 2026-12-16 통과.

### Phase 3
#### 날씨 숫자
- [x] 4-4. [NEW] 시스템 프롬프트와 탐색 지시문에 날씨 숫자 규칙이 있다.
- [x] 4-5. 수동 확인: 실제 모드 `run search`의 답변에 기온·강수확률 숫자가 없다. 2026-12-16 2번 모두 통과. 프롬프트 규칙만 넣었을 때는 숫자가 나왔다.

### 수동 확인
4-3, 4-5다. 실제 모드는 OpenAI 비용이 들어 임시 DB로 돌린다.

## 5. Prerequisites
- `.env`에 `OPENAI_API_KEY`가 있다.

## 6. Glossary
없음

## 7. Backlog
없음
