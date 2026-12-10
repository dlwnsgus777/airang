# Decisions

### Dec-1. 날씨는 전국 모두 Open-Meteo로 조회
- 영향도: foundation · 출처: ai-suggested
- 문제 — 사는 곳이 전국이라 서울 실시간 도시데이터의 날씨만으로는 121곳 밖 지역의 날씨를 알 수 없다.
- 옵션
  - (A) 모든 지역의 날씨를 Open-Meteo에서 조회한다
  - (B) 121곳 안은 서울 도시데이터 날씨, 밖은 기상청 단기예보를 쓴다
- 선택 — A
- 근거 — 키가 없어 재생 모드와 심사위원 재현이 쉽다. 한 API라 응답 해석이 하나다. 비상업 무료 범위(하루 1만 회)와 CC-BY 4.0 출처 표기 조건을 지킨다.
- 연관 설계 — Dec-2(좌표 입력) · `airang/tools/weather.py` · spec 외부 API 목록, T3 행 · plan.md Phase 3

### Dec-2. 날씨 좌표는 비서가 정하고 결과에 쓴 좌표를 남김
- 영향도: significant · 출처: ai-suggested
- 문제 — Open-Meteo 지명 검색은 한국 시·군·구 이름을 찾지 못해, 장소 이름을 좌표로 바꿀 방법이 필요하다.
- 옵션
  - (A) 비서(LLM)가 장소의 위도·경도를 정해 도구에 넘긴다
  - (B) 시·군·구 좌표표를 코드에 둔다
  - (C) 다른 지오코딩 API를 붙인다
- 선택 — A
- 근거 — 표를 관리할 필요가 없고 새 키도 없다. LLM 좌표가 틀릴 수 있으므로 결과와 메시지에 쓴 좌표를 남겨 추적할 수 있게 한다.
- 연관 설계 — Dec-1(전제) · `WeatherResult.latitude`, `WeatherResult.longitude` · plan.md Phase 3 스니핏

### Dec-3. 혼잡도는 공식 이름과 같을 때만 조회하고, 다르면 비슷한 공식 이름 후보를 돌려줌
- 영향도: significant · 출처: ai-suggested
- 문제 — 부모와 비서는 "서울숲"처럼 부르지만, 서울 API는 "서울숲공원" 같은 공식 이름만 안다.
- 옵션
  - (A) 공백을 지운 이름이 공식 이름과 같을 때만 조회한다. 다르면 "혼잡도 정보 없음"과 비슷한 공식 이름 후보를 돌려주고 비서가 다시 부른다
  - (B) 코드가 부분 일치로 가장 비슷한 장소를 골라 바로 조회한다
- 선택 — A
- 근거 — 코드가 다른 장소의 혼잡도를 근거로 쓰는 일을 막는다. T2 Dec-4처럼 같은 곳인지는 비서가 판단한다.
- 연관 설계 — T2 Dec-4(같은 판단 방식) · `match_place()`, `similar_names()` · plan.md Phase 2 스니핏, 4-6

### Dec-4. 서울 API 키가 생기기 전에는 샘플 키로 광화문·덕수궁 응답만 저장해 씀
- 영향도: local · 출처: ai-suggested
- 문제 — 아직 서울 열린데이터 키가 없다.
- 옵션
  - (A) 키 신청을 기다린 뒤 혼잡도 도구를 만든다
  - (B) 공개 샘플 키(`sample`)로 광화문·덕수궁 응답을 받아 저장하고, 도구와 테스트를 먼저 만든다
- 선택 — B
- 근거 — 샘플 키도 같은 응답 형식을 준다. 키를 받으면 실제 모드로 다른 장소 응답을 더 저장하면 된다.
- 연관 설계 — `fixtures/api/seoul/POI009.json` · plan.md 4 수동 확인, 5 Prerequisites

### Dec-5. 혼잡도는 `citydata_ppltn` API로 조회
- 영향도: local · 출처: ai-selected
- 문제 — 서울 실시간 도시데이터에는 전체 정보(`citydata`, 약 174KB)와 인구 정보만 주는 `citydata_ppltn`(약 2KB)이 있다.
- 옵션
  - (A) `citydata_ppltn`
  - (B) `citydata`
- 선택 — A
- 근거 — 필요한 혼잡도와 12시간 예측이 다 들어 있고, 저장 파일이 작다. 날씨는 Dec-1로 따로 받는다.
- 연관 설계 — `get_crowd()` · plan.md Phase 2 스니핏

### Dec-6. 도착 시각은 정시로 내려 예측 행을 고르고, 예측 시작 전은 현재 값, 범위 밖은 확인 불가
- 영향도: significant · 출처: ai-selected
- 문제 — 예측은 정시 단위(`FCST_TIME`)로 12개만 오고, 첫 예측은 응답 기준 시각의 다음 정시보다 늦을 수 있다(09:35 기준 응답의 첫 예측이 11:00).
- 옵션
  - (A) 도착 시각을 정시로 내려 같은 `FCST_TIME` 행을 쓴다. 첫 예측보다 이르면 현재 값을 기준 시각과 함께 쓴다. 마지막 예측보다 늦으면 "확인 불가"로 답한다
  - (B) 가장 가까운 예측 행을 쓴다
- 선택 — A
- 근거 — 다른 시각의 예측을 도착 시각 값처럼 쓰지 않는다. 시스템 시계 대신 응답의 기준 시각을 쓰므로 재생에서도 같은 결과가 나온다.
- 연관 설계 — spec 불변성(도착 시각 기준, 확인 불가) · `get_crowd()`, `CrowdStatus` · plan.md Phase 2 비즈니스 로직, 4-7

### Dec-7. 날씨는 도착 시각의 정시 행을 쓰고, 7일 예보 밖이면 확인 불가
- 영향도: local · 출처: ai-selected
- 문제 — Open-Meteo는 시간별 예보를 7일치(`forecast_days=7`) 준다.
- 옵션
  - (A) 정시로 내린 도착 시각과 같은 행이 없으면 "확인 불가: 예보 범위 밖"으로 답한다
  - (B) 범위 밖이면 마지막 날 값을 쓴다
- 선택 — A
- 근거 — 없는 값을 다른 시각 값으로 채우지 않는다는 spec 불변성을 따른다.
- 연관 설계 — `get_weather()` · plan.md Phase 3 비즈니스 로직, 4-11

### Dec-8. 121곳 장소 목록은 `fixtures/seoul_places.csv`에 둠
- 영향도: local · 출처: ai-selected
- 문제 — 공식 이름 매칭에 서울시 121곳 목록이 필요하다.
- 옵션
  - (A) 서울시가 내려 주는 목록(OA-21285)에서 `AREA_CD`, `AREA_NM` 두 열만 CSV로 저장한다
  - (B) 코드 안 상수로 둔다
- 선택 — A
- 근거 — 목록이 바뀌면 파일만 바꾸면 된다. 표준 `csv` 모듈로 읽어 새 의존성이 없다.
- 연관 설계 — `load_places()` · plan.md Phase 2

### Dec-9. 응답 기록 파일은 API별 폴더에 두고, 실제 모드는 덮어쓰고, 재생 모드에 파일이 없으면 확인 불가
- 영향도: significant · 출처: ai-selected
- 문제 — 실제 모드에서 저장한 응답을 재생 모드에서 같은 입력으로 찾아야 한다.
- 옵션
  - (A) `fixtures/api/seoul/{AREA_CD}.json`, `fixtures/api/weather/{위도}_{경도}.json`에 응답 본문만 저장한다. 같은 입력은 최신 응답으로 덮어쓴다
  - (B) 호출 시각을 붙여 모든 응답을 쌓는다
- 선택 — A
- 근거 — 재생에서 파일 이름이 입력만으로 정해진다. 본문만 저장하므로 URL에 든 키가 파일에 남지 않는다.
- 연관 설계 — Dec-10(오류 문장) · `Recorder`, `ReplayMissingError` · plan.md Phase 1

### Dec-10. 호출 실패는 모두 확인 불가로 돌려주고, 이유는 정해진 문장으로 씀
- 영향도: significant · 출처: ai-selected
- 문제 — httpx 오류 메시지에는 요청 URL이 들어가고, 서울 API URL에는 키가 들어간다.
- 옵션
  - (A) HTTP 오류, 재생 파일 없음, 키 없음, 응답 결과 오류, 응답 형식 오류를 잡아 "확인 불가"와 정해진 이유 문장을 돌려준다
  - (B) 예외를 그대로 비서까지 올린다
- 선택 — A
- 근거 — 비서는 실패를 "확인 불가"로 말해야 하고, 공개 저장소의 실행 기록과 LangSmith에 키가 찍히면 안 된다.
- 연관 설계 — T1 Dec-8(SecretStr) · `get_crowd()`, `get_weather()` · plan.md Phase 2·3 스니핏, 4-9, 4-12

### Dec-11. T3 도구는 보통 파이썬 함수로 만들고, LangChain 도구로 감싸는 일은 T5에서 함
- 영향도: significant · 출처: ai-selected
- 문제 — 도구를 T3에서 `@tool`로 만들지, 함수로 만들지 정해야 한다.
- 옵션
  - (A) `airang/tools/crowd.py`, `weather.py`, `recorder.py`에 결과 dataclass를 돌려주는 함수를 둔다. T5가 `@tool`로 감싸고 docstring과 메시지 문장을 정한다
  - (B) T3에서 바로 `@tool` 함수로 만든다
- 선택 — A
- 근거 — LangChain 없이 테스트할 수 있다. 도구 설명 문장은 프롬프트와 함께 T5에서 다듬는다.
- 연관 설계 — spec 4장 모듈 표(`airang/tools/`) · plan.md 3 Phase 1~3 파일 표

### Dec-12. 테스트는 `httpx.MockTransport`로 HTTP를 흉내 냄
- 영향도: local · 출처: ai-selected
- 문제 — 테스트가 실제 API를 부르면 느리고 키가 필요하다.
- 옵션
  - (A) `httpx.MockTransport`
  - (B) `respx` 같은 테스트 라이브러리를 추가한다
- 선택 — A
- 근거 — httpx에 들어 있어 새 의존성이 없다.
- 연관 설계 — `Recorder(http=...)` · plan.md 4

### Dec-13. 날씨 좌표는 소수 둘째 자리로 반올림해 요청하고 기록함
- 영향도: local · 출처: ai-selected
- 문제 — LLM이 같은 장소에 37.5446과 37.5447처럼 조금씩 다른 좌표를 주면 재생 파일을 찾지 못한다.
- 옵션
  - (A) 소수 둘째 자리(약 1km)로 반올림한다
  - (B) 받은 값을 그대로 쓴다
- 선택 — A
- 근거 — 날씨 예보 격자보다 촘촘해 값이 달라지지 않고, 재생 파일 이름이 안정된다.
- 연관 설계 — Dec-2, Dec-9 · `get_weather()` · plan.md 4-10

### Dec-14. 비슷한 공식 이름 후보는 최대 5개
- 영향도: local · 출처: ai-selected
- 문제 — "공원"처럼 짧은 이름은 121곳 중 많은 장소와 겹친다.
- 옵션
  - (A) 목록 순서대로 최대 5개
  - (B) 제한 없음
- 선택 — A
- 근거 — 비서가 읽을 결과를 짧게 유지한다. 원하는 장소가 없으면 비서가 더 구체적인 이름으로 다시 부른다.
- 연관 설계 — Dec-3 · `similar_names()` · plan.md 4-6

### Dec-15. HTTP 요청 제한 시간은 10초
- 영향도: local · 출처: ai-selected
- 문제 — API가 응답하지 않으면 비서 실행 전체가 멈춘다.
- 옵션
  - (A) 10초
  - (B) httpx 기본값 5초
- 선택 — A
- 근거 — 서울 API 응답이 느릴 때가 있어 기본값보다 여유를 둔다(추측). 넘기면 Dec-10에 따라 확인 불가가 된다.
- 연관 설계 — Dec-10 · `Recorder.get_json()` · plan.md Phase 1 스니핏

### Dec-16. 목록이 비어 생기는 IndexError도 "응답 형식 오류"로 확인 불가 처리
- 영향도: local · 출처: ai-selected
- 문제 — `FCST_YN`이 `Y`인데 예측 목록(`FCST_PPLTN`)이 비면 첫 예측을 읽을 때 `IndexError`가 나서, 계획 스니핏의 `except (KeyError, ValueError)`를 지나 호출한 쪽까지 오류가 올라갔다(T3 TDD 4번 사이클 리뷰).
- 옵션
  - (A) `IndexError`도 `KeyError`, `ValueError`와 함께 잡아 "응답 형식 오류"로 돌려준다
  - (B) `_pick`에서 빈 예측 목록을 먼저 검사한다
- 선택 — A
- 근거 — 받은 값이 없으면 확인 불가로 답한다는 불변성을 지킨다. 날씨 도구도 같은 예외 묶음을 써서 두 도구의 실패 처리가 같다.
- 연관 설계 — Dec-10 · `get_crowd()`, `get_weather()` · plan.md Phase 2·3 스니핏의 except 절
