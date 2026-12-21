import json
from datetime import datetime
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from airang import cli
from airang.assistant.judgement import Action, Judgement
from airang.assistant.questions import Question
from airang.assistant.runner import StepResult
from airang.config import Settings
from airang.domain import KST, ApprovalKind, ApprovalRequest, Child, FamilyProfile
from airang.scenario import (
    RunOutcome,
    Scenario,
    ScenarioError,
    Step,
    StepOutcome,
    action_labels,
    check_step,
    load_scenario,
    play,
    report,
    run_scenarios,
)
from airang.store import Store
from tests.test_agent import FakeChatModel
from tests.test_runner import LATER, NOW, PROFILE, _assistant, _departure, _final_judgement, _three_proposals

SCENARIO = """
name = "행동"
candidates = ["서울숲", "어린이대공원"]

[profiles."기본"]
children = ["2022-03", "2024-11"]
region = "서울 성동구"
car = false
preference = "실내"

[profiles."차 있음"]
children = ["2021-07"]
region = "서울 광진구"
car = true

[[steps]]
now = "2026-12-19 08:00"
run = "recommend"
expect = ["출발 알림"]
avoid = ["어린이대공원"]
called = ["check_crowd"]
not_called = ["search_blog"]

[[steps]]
now = "2026-12-19 08:05"
answer = "등록"
place = "서울숲"
rest = "이번엔 패스"
expect = ["답변", "추천"]
candidates = ["서울숲"]

[[steps]]
now = "2026-12-19 09:00"
message = "주말에 어디 갈까?"

[[steps]]
now = "2026-12-19 12:00"
tick = true
notified = ["서울숲"]
"""


def _write(tmp_path, text):
    path = tmp_path / "behavior" / "scenario.toml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    return path


def _result(questions=(), judgement=None, stopped_reason=None, messages=()):
    return StepResult("thread-1", "start", judgement, (), tuple(questions), stopped_reason, True, None, list(messages),
                      None)


def _question(kind, place_name):
    return Question(1, kind, place_name, f"{place_name} 질문")


def test_시나리오_파일은_프로필_시작_후보_단계의_입력과_시각과_확인_항목으로_읽힌다(tmp_path):
    # arrange
    path = _write(tmp_path, SCENARIO)

    # act
    scenario = load_scenario(path)

    # assert
    assert scenario.name == "행동"
    assert scenario.folder == path.parent
    assert scenario.candidates == ("서울숲", "어린이대공원")

    base = scenario.profiles["기본"]
    assert base.children == (Child(2022, 3), Child(2024, 11))
    assert (base.region, base.has_car, base.preference) == ("서울 성동구", False, "실내")
    with_car = scenario.profiles["차 있음"]
    assert with_car.children == (Child(2021, 7),)
    assert (with_car.region, with_car.has_car) == ("서울 광진구", True)
    assert with_car.preference in ("", None)

    run, answer, message, tick = scenario.steps
    assert run.now == datetime(2026, 12, 19, 8, 0, tzinfo=KST)
    assert (run.kind, run.value, run.place) == ("run", "recommend", None)
    assert (run.expect, run.avoid, run.called, run.not_called) == (
        ("출발 알림",), ("어린이대공원",), ("check_crowd",), ("search_blog",))
    assert run.candidates is None
    assert (answer.kind, answer.value, answer.place, answer.rest) == ("answer", "등록", "서울숲", "이번엔 패스")
    assert run.rest is None
    assert answer.expect == ("답변", "추천")
    assert answer.candidates == ("서울숲",)
    assert (message.kind, message.value) == ("message", "주말에 어디 갈까?")
    assert tick.now == datetime(2026, 12, 19, 12, 0, tzinfo=KST)
    assert (tick.kind, tick.value, tick.notified) == ("tick", "", ("서울숲",))


@pytest.mark.parametrize(
    "step",
    [
        pytest.param('now = "2026-12-19 08:00"', id="입력 없음"),
        pytest.param('now = "2026-12-19 08:00"\nmessage = "안녕"\nrun = "recommend"', id="message와 run 둘"),
        pytest.param('now = "2026-12-19 08:00"\nanswer = "좋아요"', id="없는 답"),
        pytest.param('now = "2026-12-19 08:00"\nanswer = "추가"\nrest = "좋아요"', id="나머지에 없는 답"),
        pytest.param('now = "2026-12-19 08:00"\nrun = "weekly"', id="없는 예약 실행"),
    ],
)
def test_단계_입력이_없거나_둘_이상이거나_없는_답이나_없는_예약_실행이면_시나리오_오류가_난다(tmp_path, step):
    # arrange
    text = f"""
name = "오류"

[profiles."기본"]
children = ["2022-03"]
region = "서울 성동구"
car = false

[[steps]]
{step}
"""
    path = _write(tmp_path, text)

    # act / assert
    with pytest.raises(ScenarioError):
        load_scenario(path)


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        pytest.param(
            _result(
                questions=[_question(ApprovalKind("출발 알림"), "서울숲")],
                judgement=Judgement(action=Action("추천"), reason="이유", message="메시지"),
                stopped_reason="질문 대기",
            ),
            {"출발 알림"},
            id="질문이 있으면 질문 종류",
        ),
        pytest.param(
            _result(questions=[_question(ApprovalKind("후보 추가"), "서울숲"),
                               _question(ApprovalKind("출발 알림"), "어린이대공원")]),
            {"후보 추가", "출발 알림"},
            id="질문 종류들의 집합",
        ),
        pytest.param(
            _result(judgement=Judgement(action=Action("보류"), reason="이유", message="메시지"), stopped_reason="멈춤"),
            {"보류"},
            id="질문이 없으면 판단 행동",
        ),
        pytest.param(_result(stopped_reason="모델 호출 한도"), {"모델 호출 한도"}, id="둘 다 없으면 멈춘 이유"),
        pytest.param(_result(), set(), id="모두 없으면 빈 집합"),
    ],
)
def test_행동_종류는_질문이_있으면_질문_종류_없으면_판단_행동_둘_다_없으면_멈춘_이유다(result, expected):
    # act
    labels = action_labels(result)

    # assert
    assert labels == expected


USAGE = {
    "departure": {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
    "start_judgement": {"input_tokens": 200, "output_tokens": 20, "total_tokens": 220},
    "answer_judgement": {"input_tokens": 300, "output_tokens": 30, "total_tokens": 330},
}


def _with_usage(message, usage):
    message.usage_metadata = usage
    return message


def _answer_judgement():
    return _with_usage(AIMessage(content="", tool_calls=[
        {"name": "Judgement", "args": {"action": "답변", "reason": "부모가 등록했다", "message": "등록했어요."},
         "id": "call_answer_judgement"}]), USAGE["answer_judgement"])


def _recording_model_for(models, start_responses):
    def model_for(thread_id, step):
        responses = [_answer_judgement()] if step.startswith("answer") else start_responses()
        model = FakeChatModel(responses=responses)
        models.append((step, model))
        return model

    return model_for


def _used(models, is_step):
    called = [it for step, model in models if is_step(step) for it in model.responses[:model.calls]]
    return (len(called), sum(it.usage_metadata["input_tokens"] for it in called),
            sum(it.usage_metadata["output_tokens"] for it in called))


def _scenario(steps, candidates=()):
    return Scenario("재생", Path("."), {"기본": PROFILE}, tuple(candidates), tuple(steps))


def test_재생하면_프로필을_넣고_시작_후보를_첫_단계_시각에_승인된_후보로_넣는다(tmp_path):
    # arrange
    scenario = _scenario([Step(NOW, "tick", "")], candidates=("서울숲", "어린이대공원"))
    app = _assistant(tmp_path)
    store = Store(tmp_path / "test.db")

    # act
    play(scenario, "기본", app, store)

    # assert
    assert sorted(it.name for it in store.list_recommendable(NOW)) == ["서울숲", "어린이대공원"]


def test_재생하면_예약_실행_답_알림_확인을_차례로_내고_단계마다_행동_종류와_장소와_모델_사용량을_남긴다(tmp_path):
    # arrange
    models = []
    def start_responses():
        return [_with_usage(_departure("서울숲"), USAGE["departure"]),
                _with_usage(_final_judgement(), USAGE["start_judgement"])]

    app = _assistant(tmp_path, _recording_model_for(models, start_responses))
    store = Store(tmp_path / "test.db")
    scenario = _scenario([
        Step(NOW, "run", "recommend", expect=("출발 알림",)),
        Step(LATER, "answer", "등록", expect=("답변",)),
        Step(datetime(2026, 12, 12, 9, 20, tzinfo=KST), "tick", "", notified=("서울숲",)),
    ])

    # act
    outcome = play(scenario, "기본", app, store)

    # assert
    run, answer, tick = outcome.steps
    assert (run.labels, run.places, run.failures) == (frozenset({"출발 알림"}), ("서울숲",), ())
    assert (answer.labels, answer.places, answer.failures) == (frozenset({"답변"}), (), ())
    assert (tick.places, tick.failures) == ((), ())
    assert (run.model_calls, run.input_tokens, run.output_tokens) == _used(
        models, lambda step: not step.startswith("answer"))
    assert (answer.model_calls, answer.input_tokens, answer.output_tokens) == _used(
        models, lambda step: step.startswith("answer"))
    assert answer.model_calls >= 1
    assert (tick.model_calls, tick.input_tokens, tick.output_tokens) == (0, 0, 0)
    assert outcome.passed


def test_답_단계는_place에_맞는_질문에만_답하고_맞는_질문이_없으면_그_단계가_오류로_실패하고_회차가_멈춘다(tmp_path):
    # arrange
    models = []
    app = _assistant(tmp_path, _recording_model_for(models, lambda: [_three_proposals(), _final_judgement()]))
    store = Store(tmp_path / "test.db")
    scenario = _scenario([
        Step(NOW, "message", "주말 계획 세워 줘"),
        Step(LATER, "answer", "추가", place="서울 숲"),
        Step(LATER, "answer", "추가", place="롯데월드"),
        Step(LATER, "tick", ""),
    ])

    # act
    outcome = play(scenario, "기본", app, store)

    # assert
    assert sorted(it.place_name for it in app.open_questions(LATER)) == ["국립중앙박물관", "어린이대공원"]
    assert len(outcome.steps) == 3
    assert len(outcome.steps[2].failures) == 1
    assert outcome.steps[2].failures[0].startswith("오류: ")
    assert not outcome.passed


def test_답_단계에_rest가_있으면_place에_맞는_질문에_답한_뒤_나머지_열린_질문에_rest_답을_한다(tmp_path):
    # arrange
    models = []
    app = _assistant(tmp_path, _recording_model_for(models, lambda: [_three_proposals(), _final_judgement()]))
    store = Store(tmp_path / "test.db")
    scenario = _scenario([
        Step(NOW, "message", "주말 계획 세워 줘"),
        Step(LATER, "answer", "추가", place="서울숲", rest="이번엔 패스"),
    ])

    # act
    outcome = play(scenario, "기본", app, store)

    # assert
    assert outcome.passed
    assert app.open_questions(LATER) == []
    assert [it.name for it in store.list_recommendable(LATER)] == ["서울숲"]
    assert [store.get_candidate(it).is_askable(LATER) for it in ("어린이대공원", "국립중앙박물관")] == [False, False]


def _approved_candidate(store, name, now):
    candidate = store.propose(name, "부모")
    approval = ApprovalRequest.for_candidate(name, now, store.get_schedule())
    approval.approve(now)
    store.save_approval(approval)
    candidate.add(approval)
    store.save_candidate(candidate)


def _tool_call(name):
    return AIMessage(content="", tool_calls=[{"name": name, "args": {}, "id": f"call_{name}"}])


DEPARTURE_SEOUL_FOREST = _result(questions=[_question(ApprovalKind("출발 알림"), "서울 숲")])
DEPARTURE_CHILDREN_PARK = _result(questions=[_question(ApprovalKind("출발 알림"), "어린이대공원")])
RECOMMEND_SEOUL_FOREST = _result(
    judgement=Judgement(action=Action("추천"), reason="이유", message="메시지", place="서울숲"))
CROWD_CALLED = _result(messages=[_tool_call("check_crowd")])


@pytest.mark.parametrize(
    ("checks", "results", "labels", "notified", "failure_count"),
    [
        pytest.param({"expect": ("출발 알림", "추천")}, [], {"출발 알림"}, [], 0, id="expect 목록 안"),
        pytest.param({"expect": ("출발 알림",)}, [], {"출발 알림", "후보 추가"}, [], 1, id="expect 목록 밖"),
        pytest.param({"expect": ("출발 알림",)}, [], set(), [], 1, id="expect 행동 종류 없음"),
        pytest.param({"avoid": ("서울숲",)}, [DEPARTURE_SEOUL_FOREST], set(), [], 1, id="avoid 질문 장소 띄어쓰기 달라도"),
        pytest.param({"avoid": ("서울숲",)}, [RECOMMEND_SEOUL_FOREST], set(), [], 1, id="avoid 판단 장소"),
        pytest.param({"avoid": ("서울숲",)}, [DEPARTURE_CHILDREN_PARK], set(), [], 0, id="avoid 다른 장소만"),
        pytest.param({"called": ("check_crowd",)}, [CROWD_CALLED], set(), [], 0, id="called 부름"),
        pytest.param({"called": ("check_crowd", "search_blog")}, [CROWD_CALLED], set(), [], 1, id="called 안 부름"),
        pytest.param({"not_called": ("check_crowd",)}, [CROWD_CALLED], set(), [], 1, id="not_called 부름"),
        pytest.param({"not_called": ("search_blog",)}, [CROWD_CALLED], set(), [], 0, id="not_called 안 부름"),
        pytest.param({"candidates": ("서울 숲",)}, [], set(), [], 0, id="candidates 같음"),
        pytest.param({"candidates": ("서울숲", "어린이대공원")}, [], set(), [], 1, id="candidates 다름"),
        pytest.param({"notified": ("서울숲",)}, [], set(), ["서울숲"], 0, id="notified 들어 있음"),
        pytest.param({"notified": ("서울숲",)}, [], set(), ["어린이대공원"], 1, id="notified 없음"),
        pytest.param({"expect": ("답변",), "not_called": ("check_crowd",)}, [CROWD_CALLED], {"출발 알림"}, [], 2,
                     id="어긋난 항목마다 한 줄"),
        pytest.param({}, [CROWD_CALLED], {"출발 알림"}, [], 0, id="확인 항목 없음"),
    ],
)
def test_단계에_적힌_확인_항목이_어긋나면_항목마다_실패_이유를_남기고_맞으면_실패가_없다(
        tmp_path, checks, results, labels, notified, failure_count):
    # arrange
    store = Store(tmp_path / "test.db")
    _approved_candidate(store, "서울숲", NOW)
    step = Step(NOW, "tick", "", **checks)

    # act
    failures = check_step(step, results, frozenset(labels), notified, store)

    # assert
    assert len(failures) == failure_count
    assert all(isinstance(it, str) and it for it in failures)


@pytest.mark.parametrize(
    ("failures", "passed"),
    [
        pytest.param([(), ()], True, id="모든 단계 실패 없음"),
        pytest.param([(), ("행동 종류: 기대 [], 실제 []",)], False, id="한 단계라도 실패"),
    ],
)
def test_회차는_모든_단계의_실패가_비었을_때만_통과다(failures, passed):
    # arrange
    outcome = RunOutcome("재생", "기본", 1, tuple(StepOutcome(frozenset(), (), it) for it in failures))

    # act / assert
    assert outcome.passed is passed


@pytest.mark.parametrize(("real", "mode"), [pytest.param(True, "real", id="실제"), pytest.param(False, "replay", id="재생")])
def test_시나리오_앱은_작업_폴더에_DB와_체크포인트와_실행_기록을_두고_API는_시나리오_폴더의_저장_응답으로_고정한다(
        tmp_path, monkeypatch, real, mode):
    # arrange
    built = {}

    def fake_build_app(settings, callbacks=(), recorder=None):
        built.update(settings=settings, recorder=recorder)
        return "app"

    monkeypatch.setattr(cli, "build_app", fake_build_app)
    folder = tmp_path / "behavior"
    (folder / "api" / "seoul").mkdir(parents=True)
    (folder / "api" / "seoul" / "POI009.json").write_text(json.dumps({"from": "scenario"}), encoding="utf-8")
    scenario = Scenario("행동", folder, {"기본": PROFILE}, (), ())
    work = tmp_path / "work" / "behavior" / "기본" / "1"
    llm_dir = tmp_path / "llm"

    # act
    app, store = cli.scenario_app(Settings(seoul_api_key="test-key"), scenario, work, llm_dir, real)

    # assert
    settings = built["settings"]
    assert app == "app"
    assert isinstance(store, Store)
    assert (settings.db_path, settings.checkpoint_path, settings.runs_dir) == (
        work / "airang.db", work / "checkpoints.db", work / "runs")
    assert (settings.mode, settings.llm_dir) == (mode, llm_dir)
    assert built["recorder"].mode == "replay"
    assert built["recorder"].get_json("seoul/POI009.json", None) == {"from": "scenario"}


def _fresh_app_factory(built):
    def make_app(scenario, work, llm_dir):
        work.mkdir(parents=True, exist_ok=True)
        store = Store(work / "test.db")
        built.append({"work": work, "llm_dir": llm_dir,
                      "candidates_at_start": [it.name for it in store.list_recommendable(NOW)],
                      "memories_at_start": store.list_memories(),
                      "saved_llm_files": sorted(it.name for it in (scenario.folder / "llm" / "기본").glob("*"))})
        return _assistant(work), store

    return make_app


def test_반복_실행은_프로필마다_회차마다_새_폴더에서_처음_상태로_돈다(tmp_path):
    # arrange
    built = []
    folder = tmp_path / "behavior"
    other = FamilyProfile(chat_id=2, children=(Child(2023, 1),), region="서울 광진구", has_car=False)
    scenario = Scenario("행동", folder, {"기본": PROFILE, "차 없음": other}, ("서울숲",), (Step(NOW, "tick", ""),))
    work_root = tmp_path / "runs" / "scenarios" / "20261214-090000"

    # act
    outcomes = run_scenarios([scenario], _fresh_app_factory(built), real=False, repeat=2, record=False,
                             work_root=work_root)

    # assert
    assert [(it.scenario, it.profile, it.round) for it in outcomes] == [
        ("행동", "기본", 1), ("행동", "기본", 2), ("행동", "차 없음", 1), ("행동", "차 없음", 2)]
    assert [it["work"] for it in built] == [
        work_root / "behavior" / "기본" / "1", work_root / "behavior" / "기본" / "2",
        work_root / "behavior" / "차 없음" / "1", work_root / "behavior" / "차 없음" / "2"]
    assert all(it["candidates_at_start"] == [] and it["memories_at_start"] == [] for it in built)


@pytest.mark.parametrize(
    ("real", "record", "expected", "saved_files_at_build"),
    [
        pytest.param(False, False, ["saved", "saved"], [["old.json"], ["old.json"]], id="재생"),
        pytest.param(True, False, ["work", "work"], [["old.json"], ["old.json"]], id="실제"),
        pytest.param(True, True, ["saved", "work"], [[], []], id="실제 기록"),
    ],
)
def test_모델_기록_폴더는_재생이면_시나리오_폴더_실제면_회차_폴더_기록하는_1회차면_비운_시나리오_폴더다(
        tmp_path, real, record, expected, saved_files_at_build):
    # arrange
    built = []
    folder = tmp_path / "behavior"
    saved = folder / "llm" / "기본"
    saved.mkdir(parents=True)
    (saved / "old.json").write_text("{}", encoding="utf-8")
    scenario = Scenario("행동", folder, {"기본": PROFILE}, (), (Step(NOW, "tick", ""),))
    work_root = tmp_path / "runs" / "scenarios" / "20261214-090000"

    # act
    run_scenarios([scenario], _fresh_app_factory(built), real=real, repeat=2, record=record, work_root=work_root)

    # assert
    assert [it["llm_dir"] for it in built] == [
        saved if kind == "saved" else it["work"] / "llm" for kind, it in zip(expected, built)]
    assert [it["saved_llm_files"] for it in built] == saved_files_at_build


def _round(profile, round, place, failure=None, calls=0, input_tokens=0, output_tokens=0):
    first = StepOutcome(frozenset({"출발 알림"}), (place,) if place else (), (), calls, input_tokens, output_tokens)
    second = StepOutcome(frozenset({"답변"}), (), (failure,) if failure else ())
    return RunOutcome("행동", profile, round, (first, second))


@pytest.mark.parametrize(
    ("model", "real", "mode", "cost"),
    [
        pytest.param("gpt-6-luna", True, "실제", "$0.150", id="가격 표에 있는 모델"),
        pytest.param("unknown-model", False, "재생", "-", id="가격 표에 없는 모델"),
    ],
)
def test_결과_표는_시나리오와_프로필마다_통과율_모델_호출_토큰_비용_추천_장소를_보이고_실패_이유를_회차와_단계로_적는다(
        model, real, mode, cost):
    # arrange
    base = [_round("기본", n, "어린이대공원" if n == 5 else "서울숲",
                   failure="행동 종류: 기대 ['답변'], 실제 ['보류']" if n == 3 else None,
                   calls=2, input_tokens=200_000, output_tokens=20_000) for n in range(1, 6)]
    with_car = [_round("차 있음", n, None) for n in range(1, 6)]

    # act
    text = report(base + with_car, model, real)

    # assert
    lines = text.splitlines()
    head = next(it for it in lines if it.strip())
    assert model in head and mode in head and "5" in head
    table = [[cell.strip() for cell in it.strip().strip("|").split("|")] for it in lines if it.startswith("|")]
    rows = {(it[0], it[1]): it for it in table if it[0] == "행동"}
    base_row = rows[("행동", "기본")]
    assert base_row[2] == "4/5 (80%)"
    assert [int(it.replace(",", "")) for it in base_row[3:6]] == [10, 1_000_000, 100_000]
    assert base_row[6] == cost
    assert base_row[7] == "서울숲 4, 어린이대공원 1"
    assert rows[("행동", "차 있음")][2] == "5/5 (100%)"
    assert "- 행동 · 기본 · 3회차 · 2단계: 행동 종류: 기대 ['답변'], 실제 ['보류']" in lines
    assert sum(it.startswith("- ") for it in lines) == 1
