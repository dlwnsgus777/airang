# Decisions

### Dec-1. 실패하는 `.env.example` 테스트는 키 목록에서 텔레그램을 빼서 고친다
영향도: local · 출처: ai-suggested

- 문제: 12/19 커밋 8916846이 `.env.example`에서 `TELEGRAM_BOT_TOKEN`을 뺐는데 `tests/test_env_example.py`는 그 키를 요구해 main에서 1개가 실패한다.
- 옵션: (A) 테스트의 `SECRET_KEYS`에서 텔레그램을 뺀다 (B) `.env.example`에 텔레그램 줄을 되살린다
- 선택: A. 안 쓰는 `Settings.telegram_bot_token`도 지운다.
- 근거: 텔레그램은 구현하지 않았다. 남은 키 3개 검사는 그대로 둔다.
- 연관 설계: plan.md Phase 1

### Dec-2. [이번엔 패스] 기억이 영구로 남는 결함은 이번에 코드를 고치지 않고 한계 문구만 바로잡는다
영향도: significant · 출처: ai-suggested

- 문제: `runner.py`의 `_apply_rejection`이 [이번엔 패스]를 날짜 없는 기억으로 저장해, 다음 주 모델이 아직 패스 중으로 읽는다. 기록 08의 침묵 이유가 여기서 나왔다.
- 옵션: (A) 코드 수정 후 재생 장면 재녹화·영상 재촬영 (B) 설명서 한계 1번 문구만 바로잡는다
- 선택: B
- 근거: 마감이 2026-12-22 20:00이고, A는 OpenAI 비용과 재촬영이 든다. 사용자가 "2번까지"를 승인했다.
- 연관 설계: plan.md Phase 2, 7-1
