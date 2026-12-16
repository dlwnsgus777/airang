import sqlite3
from datetime import date, datetime, time

import pytest
from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from airang import cli
from airang.app import CHECKPOINT_SERDE
from airang.assistant.questions import Question
from airang.assistant.runner import Assistant
from airang.config import Settings
from airang.domain import KST, Alert, ApprovalKind, ApprovalRequest, CandidateStatus, Child, Reminder, Schedule
from airang.store import Store
from tests.test_agent import FakeChatModel, _deps


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.fixture(autouse=True)
def no_settings_file(monkeypatch):
    def fail():
        raise AssertionError("테스트는 설정 파일을 읽지 않는다")

    monkeypatch.setattr(cli, "load_settings", fail)


def _checkpointer(tmp_path):
    return SqliteSaver(sqlite3.connect(tmp_path / "checkpoints.db", check_same_thread=False))


def _test_deps(tmp_path):
    return _deps(tmp_path, Settings(seoul_api_key="test-key", AIRANG_RUNS_DIR=tmp_path / "runs"))


def _app(tmp_path):
    return Assistant(_test_deps(tmp_path), _checkpointer(tmp_path), lambda thread_id, step: FakeChatModel(responses=[]))


def _store(tmp_path):
    return Store(tmp_path / "test.db")


@pytest.mark.parametrize(("child", "expected"), [
    ("2021-05", Child(birth_year=2021, birth_month=5)),
    ("2021-05:지우", Child(birth_year=2021, birth_month=5, name="지우")),
], ids=["이름 없이", "생년월 뒤에 이름"])
def test_profile_명령은_아이_사는_곳_차_여부를_프로필로_저장한다(tmp_path, child, expected):
    code = cli.main(["profile", "--child", child, "--region", "성남시", "--car"], _app(tmp_path))

    profile = _store(tmp_path).get_profile()
    assert code == 0
    assert profile.children == (expected,)
    assert profile.region == "성남시"
    assert profile.has_car is True


@pytest.mark.parametrize("argv, expected", [
    (["schedule", "ok"], Schedule()),
    (["schedule", "change", "--search", "목 21:00", "--recommend", "일 07:30"],
     Schedule(search_weekday=3, search_time=time(21, 0), recommend_weekday=6, recommend_time=time(7, 30))),
    (["schedule", "off"], Schedule(notifications_on=False)),
], ids=["기본 예약에 알림 켬", "바꾼 예약 시각", "알림 끔"])
def test_schedule_명령은_기본_바꾼_시각_알림_끔_세_가지_선택을_저장한다(tmp_path, argv, expected):
    _store(tmp_path).save_schedule(Schedule(search_weekday=4, search_time=time(22, 0), notifications_on=False))

    code = cli.main(argv, _app(tmp_path))

    assert code == 0
    assert _store(tmp_path).get_schedule() == expected


ASKED_AT = "2026-12-09 20:05"
ANSWERED_AT = "2026-12-09 21:00"


def _proposal():
    return AIMessage(content="", tool_calls=[
        {"name": "propose_candidate",
         "args": {"place_name": "서울숲", "source": "부모", "message": "서울숲을 후보에 넣을까요?"},
         "id": "call_proposal"}])


def _judgement():
    return AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "답변", "reason": "부모가 서울숲을 추가했다", "message": "서울숲을 후보에 넣었어요."},
         "id": "call_judgement"}])


def _asking_app(tmp_path, steps=None):
    def model_for(thread_id, step):
        if steps is not None:
            steps.append(step)
        return FakeChatModel(responses=[_proposal()] if step == "start" else [_judgement()])

    return Assistant(_test_deps(tmp_path), _checkpointer(tmp_path), model_for)


def _asked(app):
    cli.main(["message", "주변에 갈 만한 곳 물어봐 줘", "--now", ASKED_AT], app)


def test_질문으로_멈춘_message_명령은_질문_번호와_장소를_출력한다(tmp_path, capsys):
    code = cli.main(["message", "주변에 갈 만한 곳 물어봐 줘", "--now", ASKED_AT], _asking_app(tmp_path))

    assert code == 0
    assert "[질문 1] 서울숲" in capsys.readouterr().out


def test_questions_명령은_답을_기다리는_질문을_번호와_함께_출력한다(tmp_path, capsys):
    app = _asking_app(tmp_path)
    _asked(app)
    capsys.readouterr()

    code = cli.main(["questions", "--now", ANSWERED_AT], app)

    assert code == 0
    assert "[질문 1] 서울숲" in capsys.readouterr().out


def test_answer_명령으로_후보_질문에_추가를_누르면_후보가_추가되고_결과를_출력한다(tmp_path, capsys):
    app = _asking_app(tmp_path)
    _asked(app)
    capsys.readouterr()

    code = cli.main(["answer", "1=추가", "--now", ANSWERED_AT], app)

    assert code == 0
    assert "서울숲을 후보에 넣었어요." in capsys.readouterr().out
    assert _store(tmp_path).get_candidate("서울숲").status == CandidateStatus.ADDED


def test_answer_명령으로_후보_질문에_등록을_누르면_오류_문장을_출력하고_종료_코드_1로_끝난다(tmp_path, capsys):
    app = _asking_app(tmp_path)
    _asked(app)
    capsys.readouterr()

    code = cli.main(["answer", "1=등록", "--now", ANSWERED_AT], app)

    assert code == 1
    assert "누를 수 없습니다" in capsys.readouterr().out
    assert _store(tmp_path).get_candidate("서울숲").status == CandidateStatus.PROPOSED


def test_tick_명령은_출발_시각이_된_출발_알림을_출력한다(tmp_path, capsys):
    asked_at = datetime(2026, 12, 9, 20, 5, tzinfo=KST)
    approval = ApprovalRequest.for_departure("서울숲", datetime(2026, 12, 12, 10, 20, tzinfo=KST), asked_at)
    approval.approve(asked_at)
    _store(tmp_path).save_reminder(Reminder.schedule(approval))

    code = cli.main(["tick", "--now", "2026-12-12 10:20"], _app(tmp_path))

    assert code == 0
    assert "[출발 알림] 서울숲 — 12-12 10:20 출발" in capsys.readouterr().out


def _scheduled_alert(tmp_path, text, due_date, notify_at, weekly):
    _store(tmp_path).save_alert(Alert(text=text, due_date=due_date, notify_at=notify_at, weekly=weekly, approval_id=1))


def test_tick은_출발_알림_다음에_시각이_된_일정_알림을_내용과_알림_시각으로_보이고_매주_알림에는_매주를_붙인다(tmp_path, capsys):
    # arrange
    _store(tmp_path).save_reminder(Reminder("서울숲", datetime(2026, 12, 21, 20, 0, tzinfo=KST)))
    _scheduled_alert(tmp_path, "체육복", date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST), weekly=False)
    _scheduled_alert(tmp_path, "낮잠 이불", date(2026, 12, 18), datetime(2026, 12, 17, 20, 0, tzinfo=KST), weekly=True)

    # act
    code = cli.main(["tick", "--now", "2026-12-21 20:00"], _app(tmp_path))

    # assert
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "[출발 알림] 서울숲 — 12-21 20:00 출발",
        "[일정 알림] 낮잠 이불 — 12-17 20:00 (매주)",
        "[일정 알림] 체육복 — 12-21 20:00",
    ]


@pytest.mark.parametrize("kind, buttons", [
    (ApprovalKind.CANDIDATE_ADD, "(추가/패스/다시보지않기)"),
    (ApprovalKind.DEPARTURE, "(등록/패스/다시보지않기)"),
    (ApprovalKind.SCHEDULE_ALERT, "(등록/패스)"),
], ids=["후보 추가", "출발 알림", "일정 알림"])
def test_질문_줄은_그_질문에_누를_수_있는_버튼만_안내한다(capsys, kind, buttons):
    # arrange
    question = Question(approval_id=1, kind=kind, place_name="체육복", message="챙길까요?")

    # act
    cli._print_question(question)

    # assert
    assert capsys.readouterr().out == f"[질문 1] 체육복 — 챙길까요? {buttons}\n"


def test_모델은_실행_단계마다_다른_기록_폴더를_쓴다(tmp_path):
    steps = []
    app = _asking_app(tmp_path, steps)

    _asked(app)
    cli.main(["answer", "1=추가", "--now", ANSWERED_AT], app)

    assert steps == ["start", "answer-1"]


def test_run_명령은_예약_실행을_하고_막히면_멈춘_이유를_출력한다(tmp_path, capsys):
    code = cli.main(["run", "recommend", "--now", "2026-12-12 08:00"], _app(tmp_path))

    assert code == 0
    assert "멈춘 이유: 가족 프로필이 없습니다." in capsys.readouterr().out


def test_설정으로_만든_비서는_설정의_DB_파일에_저장한다(tmp_path):
    settings = Settings(AIRANG_MODE="replay", AIRANG_DB_PATH=tmp_path / "airang.db",
                        AIRANG_CHECKPOINT_PATH=tmp_path / "checkpoints.db", AIRANG_LLM_DIR=tmp_path / "llm",
                        AIRANG_RUNS_DIR=tmp_path / "runs")

    code = cli.main(["profile", "--child", "2021-05", "--region", "성남시"], cli.build_app(settings))

    assert code == 0
    assert Store(tmp_path / "airang.db").get_profile().region == "성남시"


@pytest.mark.parametrize("argv, expected_now", [
    (["chat", "--now", "2026-12-19 08:00"], datetime(2026, 12, 19, 8, 0, tzinfo=KST)),
    (["chat"], None),
], ids=["--now 시각을 넘긴다", "--now가 없으면 None을 넘긴다"])
def test_chat_명령은_설정과_지정한_시각으로_대화_화면을_연다(monkeypatch, argv, expected_now):
    settings = Settings(seoul_api_key="test-key")
    opened = []
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "run_chat", lambda given, now: opened.append((given, now)) or 0)

    code = cli.main(argv)

    assert code == 0
    assert opened == [(settings, expected_now)]


def test_message_명령도_블로그_검색결과를_판단_메시지보다_먼저_보여_준다(tmp_path, capsys):
    search = AIMessage(content="", tool_calls=[
        {"name": "search_blog_posts", "args": {"query": "서울숲"}, "id": "call_blog"}])
    app = Assistant(_test_deps(tmp_path), _checkpointer(tmp_path),
                    lambda thread_id, step: FakeChatModel(responses=[search, _judgement()]))

    code = cli.main(["message", "서울숲 후기 찾아 줘", "--now", ASKED_AT], app)

    out = capsys.readouterr().out
    assert code == 0
    assert "┌─ 예시 데이터(재생 모드) · 관련도순 1건" in out
    assert out.index("검색어: 서울숲") < out.index("서울숲을 후보에 넣었어요.")


def test_체크포인트는_비서_판단을_경고_없이_그대로_되살린다(caplog):
    from airang.assistant.judgement import Action, Evidence, Judgement

    judgement = Judgement(action=Action.RECOMMEND, reason="한산하다", message="서울숲 어때요?", place="서울숲",
                          arrival_at="2026-12-12 10:00", evidence=[Evidence(place="서울숲", crowd_level="여유")])

    restored = CHECKPOINT_SERDE.loads_typed(CHECKPOINT_SERDE.dumps_typed({"judgement": judgement}))

    assert restored == {"judgement": judgement}
    assert "Deserializing unregistered type" not in caplog.text


NOTICE_AT = "2026-12-14 20:00"


def test_notice_명령은_알림장_파일_내용을_알림장_표시와_함께_비서에게_보내고_결과를_출력한다(tmp_path, capsys):
    # arrange
    notice = tmp_path / "notice.txt"
    notice.write_text("\n내일 체육복\n금요일 낮잠 이불\n", encoding="utf-8")
    received = []
    thread_ids = []

    class CapturingChatModel(FakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            received.append(messages)
            return super()._generate(messages, stop, run_manager, **kwargs)

    def model_for(thread_id, step):
        thread_ids.append(thread_id)
        return CapturingChatModel(responses=[_judgement()])

    app = Assistant(_test_deps(tmp_path), _checkpointer(tmp_path), model_for)

    # act
    code = cli.main(["notice", str(notice), "--now", NOTICE_AT], app)

    # assert
    human = [it for it in received[0] if it.type == "human"]
    assert code == 0
    assert str(human[-1].content).endswith("알림장:\n내일 체육복\n금요일 낮잠 이불")
    assert "서울숲을 후보에 넣었어요." in capsys.readouterr().out
    assert thread_ids[0].endswith("-notice")


def _no_model(thread_id, step):
    raise AssertionError("비서를 부르면 안 된다")


@pytest.mark.parametrize("content, expected", [
    (None, "알림장 파일을 찾지 못했습니다: {path}"),
    ("", "알림장이 비어 있습니다."),
    ("  \n\t\n", "알림장이 비어 있습니다."),
], ids=["파일이 없음", "빈 파일", "빈칸만 있는 파일"])
def test_알림장_파일이_없거나_비어_있으면_notice_명령은_비서를_부르지_않고_이유를_출력하고_종료_코드_1로_끝난다(
        tmp_path, capsys, content, expected):
    # arrange
    notice = tmp_path / "notice.txt"
    if content is not None:
        notice.write_text(content, encoding="utf-8")
    app = Assistant(_test_deps(tmp_path), _checkpointer(tmp_path), _no_model)

    # act
    code = cli.main(["notice", str(notice), "--now", NOTICE_AT], app)

    # assert
    assert code == 1
    assert capsys.readouterr().out == expected.format(path=notice) + "\n"


SCENARIO_FILE = """
name = "행동"

[profiles."기본"]
children = ["2022-03"]
region = "서울 성동구"
car = false

[[steps]]
now = "2026-12-19 12:00"
tick = true
{checks}
"""


def _scenario_file(tmp_path, checks="", folder="behavior"):
    path = tmp_path / folder / "scenario.toml"
    path.parent.mkdir()
    path.write_text(SCENARIO_FILE.format(checks=checks), encoding="utf-8")
    return path


def _run_scenarios_with_fake_app(monkeypatch, tmp_path):
    built = []
    settings = Settings(seoul_api_key="test-key", AIRANG_RUNS_DIR=tmp_path / "runs")

    def fake_scenario_app(settings, scenario, work, llm_dir, real):
        work.mkdir(parents=True, exist_ok=True)
        built.append(work)
        app = Assistant(_test_deps(work), _checkpointer(work), lambda thread_id, step: FakeChatModel(responses=[]))
        return app, _store(work)

    def no_build_app(*args, **kwargs):
        raise AssertionError("scenario 명령은 build_app을 미리 부르지 않는다")

    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "scenario_app", fake_scenario_app)
    monkeypatch.setattr(cli, "build_app", no_build_app)
    return built


@pytest.mark.parametrize("checks, expected_code", [
    ("", 0),
    ('notified = ["서울숲"]', 1),
], ids=["모두 통과", "실패 있음"])
def test_scenario_명령은_시나리오를_돌려_결과_표를_출력하고_모두_통과하면_0_실패가_있으면_1로_끝난다(
        tmp_path, monkeypatch, capsys, checks, expected_code):
    # arrange
    built = _run_scenarios_with_fake_app(monkeypatch, tmp_path)
    path = _scenario_file(tmp_path, checks)
    report_path = tmp_path / "report.md"

    # act
    code = cli.main(["scenario", str(path), "--report", str(report_path)])

    # assert
    out = capsys.readouterr().out
    assert code == expected_code
    assert "행동" in out and "기본" in out
    assert report_path.read_text(encoding="utf-8").strip() in out
    assert report_path.read_text(encoding="utf-8").strip()
    assert len(built) == 1
    assert built[0].is_relative_to(tmp_path / "runs" / "scenarios")


def test_record를_real_없이_주면_시나리오를_돌리지_않고_이유를_출력하고_1로_끝난다(tmp_path, monkeypatch, capsys):
    # arrange
    built = _run_scenarios_with_fake_app(monkeypatch, tmp_path)
    path = _scenario_file(tmp_path)

    # act
    code = cli.main(["scenario", str(path), "--record"])

    # assert
    assert code == 1
    assert "--record는 --real과 함께 씁니다." in capsys.readouterr().out
    assert built == []


def test_시나리오_파일이_형식에_맞지_않으면_scenario_명령은_오류를_출력하고_1로_끝난다(tmp_path, monkeypatch, capsys):
    # arrange
    built = _run_scenarios_with_fake_app(monkeypatch, tmp_path)
    path = _scenario_file(tmp_path, 'run = "weekly"')

    # act
    code = cli.main(["scenario", str(path)])

    # assert
    assert code == 1
    assert "weekly" in capsys.readouterr().out
    assert built == []


@pytest.mark.parametrize(("error", "expected"), [
    (ModelRateLimitError("429"), "오늘 모델 사용 한도를 다 썼습니다. 한도가 풀린 뒤 다시 말해 주세요."),
    (ModelError("Request timed out. {detail}"), "비서를 부르지 못했습니다: Request timed out."),
], ids=["한도 초과", "시간 초과"])
def test_모델_호출이_실패하면_오류_기록_대신_한_줄로_알리고_실패로_끝난다(tmp_path, capsys, error, expected):
    # arrange
    def fail(thread_id, step):
        raise error

    app = Assistant(_test_deps(tmp_path), _checkpointer(tmp_path), fail)

    # act
    code = cli.main(["message", "안녕", "--now", "2026-12-16 10:00"], app)

    # assert
    assert code == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == expected
