# Decisions

### Dec-1. 도메인 규칙과 SQLite 저장을 두 모듈로 나눔
- 영향도: foundation · 출처: ai-suggested
- 문제 — spec은 `store.py` 하나에 SQLite 저장과 불변성을 함께 둔다고 적었다.
- 옵션
  - (A) `store.py` 하나에 모두 둔다
  - (B) `domain.py`에 규칙을, `store.py`에 SQLite 읽기·쓰기를 둔다
- 선택 — B
- 근거 — 규칙을 DB 없이 테스트할 수 있고, 도메인이 인프라에 의존하지 않는다.
- 연관 설계 — `airang/domain.py`, `airang/store.py` · spec 4장 모듈 표 · plan.md Phase 1, Phase 2

### Dec-2. 후보 질문은 한 번만 보내고 다음 탐색 예정 시각에 만료
- 영향도: significant · 출처: ai-suggested
- 문제 — 답이 없는 후보 추가 질문을 언제까지 유효하게 두고, 다시 보낼지 정해야 했다.
- 옵션
  - (A) 매일 다시 보내 재촉한다
  - (B) 한 번 보내고, 다음 주중 탐색 예정 시각까지 유효하게 둔다. 답을 기다리는 장소는 다시 묻지 않는다
- 선택 — B
- 근거 — 재촉은 부모가 알림을 끄게 만들고, 판단 정확성의 "중복에는 개입하지 않음"을 어긴다.
- 연관 설계 — spec 불변성(질문 만료) · `ApprovalRequest`, `Store.has_pending_question()` · plan.md Phase 1·2

### Dec-3. 만료 시각은 탐색 실행 여부와 관계없이 예정 시각으로 계산
- 영향도: significant · 출처: ai-selected
- 문제 — 알림 끔 상태에서는 탐색이 실행되지 않아, 실행을 기준으로 하면 "이번엔 패스"와 질문이 영원히 만료되지 않는다.
- 옵션
  - (A) 거절하거나 질문한 시점에 다음 탐색 예정 시각을 계산해 저장한다
  - (B) 탐색이 실제로 실행될 때 만료시킨다
- 선택 — A
- 근거 — 만료 시각이 저장 시점에 정해져 규칙이 단순하고, 알림 끔과 상관없이 동작한다.
- 연관 설계 — Dec-2 · `Schedule.next_search_at()` · plan.md Phase 1 스니핏

### Dec-4. 같은 장소 판단은 비서가 하고 코드는 공백만 지움
- 영향도: significant · 출처: user-suggested
- 문제 — "서울숲공원"과 "서울숲"을 합치려고 코드에 끝말 목록을 두면 서로 다른 장소를 합칠 위험이 있다.
- 옵션
  - (A) 코드가 공백 제거와 끝말("공원") 제거로 합친다
  - (B) 코드는 공백만 지우고 비교한다. 같은 곳인지는 비서가 기존 후보 목록을 보고 판단하고, 애매하면 부모에게 묻는다
- 선택 — B
- 근거 — 판단이 필요한 일은 비서에게 맡기고, 코드는 틀릴 수 없는 비교만 한다.
- 연관 설계 — spec 불변성(같은 장소) · `normalize_place_name()` · T5 판단 기준 프롬프트 · plan.md Phase 1

### Dec-5. 침묵 조건을 코드 규칙으로 만듦
- 영향도: significant · 출처: ai-suggested
- 문제 — "부모가 그 주말 일정이 있다고 말함"과 "같은 추천을 이미 보냄"을 프롬프트로만 판단할지 코드로 지킬지 정해야 했다.
- 옵션
  - (A) T2에서 주말 일정과 보낸 추천을 저장하고, "이번 주말 추천 가능 여부"를 이유와 함께 돌려주는 규칙을 만든다
  - (B) T5 프롬프트에서 비서가 기억 문장을 보고 판단한다
- 선택 — A
- 근거 — 모델이 놓쳐도 규칙이 "불가"를 돌려주는 한 추천이 나가지 않는다.
- 연관 설계 — `check_weekend_recommendation()` · T5 도구 설명 · plan.md Phase 1·2

### Dec-6. "같은 추천"은 같은 주말 안에서만 비교
- 영향도: local · 출처: ai-suggested
- 문제 — 이미 보낸 추천과 같은지 비교하는 범위를 정해야 했다.
- 옵션
  - (A) 같은 주말 안에서만 비교한다
  - (B) 주를 넘어서도 비교한다
- 선택 — A
- 근거 — 한적한 곳은 매주 같을 수 있고, 싫은 장소는 [다시 보지 않기]로 거절하면 된다.
- 연관 설계 — Dec-5 · `check_weekend_recommendation()` · plan.md Phase 1

### Dec-7. 도메인 객체는 dataclass, 저장은 표준 sqlite3
- 영향도: foundation · 출처: ai-selected
- 문제 — 도메인 객체와 DB 접근에 쓸 도구를 정해야 했다.
- 옵션
  - (A) `dataclass`와 표준 라이브러리 `sqlite3`
  - (B) pydantic 모델과 SQLAlchemy 같은 ORM
- 선택 — A
- 근거 — 새 의존성 없이 표가 몇 개뿐인 저장소를 만들 수 있고, 도메인이 외부 라이브러리에 묶이지 않는다.
- 연관 설계 — Dec-1 · `airang/domain.py`, `airang/store.py` · plan.md Phase 1·2 스니핏

### Dec-8. 시각은 서울 시간대가 붙은 datetime으로 다룸
- 영향도: significant · 출처: ai-selected
- 문제 — 만료, 출발 시각, 예약 시각 계산에 쓰는 시각의 형태를 정해야 했다.
- 옵션
  - (A) `ZoneInfo("Asia/Seoul")`이 붙은 `datetime`. 시간대가 없는 값은 거부한다
  - (B) 시간대 없는 `datetime`
- 선택 — A
- 근거 — 서울 API의 시각과 노트북 시계를 같은 기준으로 비교할 수 있고, 시간대 실수를 오류로 잡는다.
- 연관 설계 — spec("지금"을 인자로 받음) · `KST`, `require_kst()` · plan.md Phase 1

### Dec-9. 나이는 출생 연월 기준 만 나이(년·개월)
- 영향도: local · 출처: ai-selected
- 문제 — 출생일 없이 연월만 받으므로 나이가 바뀌는 날을 정해야 했다.
- 옵션
  - (A) 출생 월의 1일에 개월 수가 늘어난다고 본다
  - (B) 출생 월의 말일에 늘어난다고 본다
- 선택 — A
- 근거 — 유아는 개월 수로 장소가 갈리는데, 하루 차이는 추천에 영향이 없고 계산이 단순하다.
- 연관 설계 — `Child.age()` · plan.md Phase 1

### Dec-10. 사는 구는 서울 25개 구만 받음 [SUPERSEDED by Dec-16]
- 영향도: local · 출처: ai-selected
- 문제 — 날씨 지점을 사는 구로 고르므로, 프로필의 구가 서울이 아니면 날씨를 정할 수 없다.
- 옵션
  - (A) 서울 25개 구 목록에 없으면 프로필 저장을 거부한다
  - (B) 아무 문자열이나 받는다
- 선택 — A
- 근거 — spec은 서울 밖을 범위에서 뺐고, 잘못된 구는 T3 날씨 지점 선택을 깨뜨린다.
- 연관 설계 — `SEOUL_DISTRICTS`, `FamilyProfile` · T3 날씨 지점 · plan.md Phase 1

### Dec-11. 가족 프로필은 한 가족만 저장
- 영향도: local · 출처: ai-selected
- 문제 — 저장소가 여러 가족을 구분해야 하는지 정해야 했다.
- 옵션
  - (A) 한 가족만 저장한다. 텔레그램 대화 ID를 프로필에 함께 둔다
  - (B) 대화 ID별로 여러 가족을 저장한다
- 선택 — A
- 근거 — spec은 부모 한 사람을 돕는 비서이고, 여러 가족 지원은 범위 밖이다.
- 연관 설계 — `Store.save_profile()` · T7 텔레그램 · plan.md Phase 2

### Dec-12. 승인 전 실행 금지는 승인된 요청을 인자로 받아 지킴
- 영향도: significant · 출처: ai-selected
- 문제 — 후보 추가와 출발 알림 등록이 승인 없이 실행되지 않음을 코드로 보장하는 방법을 정해야 했다.
- 옵션
  - (A) `Candidate.add()`와 `Reminder.schedule()`가 승인된 `ApprovalRequest`를 인자로 받고, 승인 상태와 대상이 맞지 않으면 오류를 낸다
  - (B) 호출하는 쪽이 승인 여부를 확인한다
- 선택 — A
- 근거 — 승인 없이 부를 수 있는 경로 자체가 없어진다.
- 연관 설계 — `ApprovalRequest`, `Candidate.add()`, `Reminder.schedule()` · T6 승인 멈춤·재개 · plan.md Phase 1

### Dec-13. DB 파일 경로는 설정 AIRANG_DB_PATH로 정함
- 영향도: local · 출처: ai-suggested
- 문제 — `Store(path)`는 경로를 받기만 하고, 실제로 어느 파일을 쓸지 정하는 곳이 없었다.
- 옵션
  - (A) `Settings.db_path`를 추가하고 `AIRANG_DB_PATH`에서 읽는다. 기본값은 저장소 루트의 `airang.db`다
  - (B) 코드에 경로를 고정한다
- 선택 — A
- 근거 — 실행과 시나리오 재생에서 DB 파일을 바꿔 쓸 수 있고, 다른 실행 설정과 같은 곳에서 관리한다.
- 연관 설계 — T1 Dec-4(pydantic-settings) · `airang/config.py`, `.env.example` · plan.md Phase 2

### Dec-14. 승인 종류가 다르면 실행하지 않음
- 영향도: local · 출처: ai-selected
- 문제 — 후보 추가 승인을 출발 알림 등록에 넘기는 경우를 어떻게 다룰지 계획에 없었다.
- 옵션
  - (A) 승인 종류가 맞지 않으면 `NotApprovedError`를 낸다
  - (B) 승인 상태만 확인한다
- 선택 — A
- 근거 — 한 종류의 승인으로 다른 외부 행동이 실행되면 승인 전 실행 금지 규칙이 깨진다.
- 연관 설계 — Dec-12(확장) · `Candidate.add()`, `Reminder.schedule()` · plan.md Phase 1 4-10

### Dec-15. 다시 보지 않기 장소는 승인이 있어도 추가하지 않음
- 영향도: local · 출처: ai-selected
- 문제 — 후보 추가 질문이 대기 중일 때 부모가 다시 보지 않기를 누르고, 만료 전 옛 승인 버튼을 누르면 그 장소가 다시 추가될 수 있었다. 계획 스니핏에도 이 빈틈이 있었다.
- 옵션
  - (A) `Candidate.add()`가 다시 보지 않기 후보에는 `NeverAgainError`를 낸다
  - (B) 승인 요청을 다시 보지 않기 때 닫는 것을 호출하는 쪽에 맡긴다
- 선택 — A
- 근거 — 다시 보지 않기는 어떤 경우에도 다시 추천하지 않는 규칙이라 도메인에서 막는다.
- 연관 설계 — Dec-12(보완) · `Candidate.add()` · plan.md Phase 1 4-7

### Dec-16. 사는 곳은 전국의 시·군·구를 받음
- 영향도: significant · 출처: user-suggested
- 문제 — Dec-10은 사는 곳의 제약과 장소의 제약을 섞었다. 혼잡도는 서울 121곳만 알 수 있지만, 서울 밖에 살며 집 주변이나 서울로 나들이 가는 가족도 사용자다.
- 옵션
  - (A) 서울 25개 구만 받는다
  - (B) 서울·경기·인천의 시·군·구만 받는다
  - (C) 전국의 시·군·구를 받는다
- 선택 — C
- 근거 — 사는 곳은 검색 지역의 기본값과 날씨 조회에만 쓴다. 혼잡도는 서울 121곳 장소에만 쓰고, 그 밖의 장소는 "혼잡도 정보 없음"으로 알린다.
- 연관 설계 — Dec-10(대체) · `FamilyProfile.region`, `profile` 테이블 · T3 전국 날씨 조회 · T4 블로그 검색 지역 인자 · T5 검색 지역 판단 · plan.md 1 외부 제약·도메인 규칙·불변성, Phase 1·2 스니핏, 4-2
- 변경 히스토리 — Dec-10 대체, 사용자 승인
