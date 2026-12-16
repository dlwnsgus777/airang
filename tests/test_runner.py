import json
import sqlite3
from datetime import date, datetime, time

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from airang.assistant.approvals import departure_lines
from airang.assistant.runner import RECOMMEND_MESSAGE, SEARCH_MESSAGE, Assistant
from airang.assistant.tools import BLOG_NOTICE, ToolLog
from airang.config import Settings
from airang.domain import (
    KST,
    Alert,
    Answer,
    ApprovalExpiredError,
    ApprovalKind,
    ApprovalRequest,
    ApprovalStatus,
    CandidateStatus,
    Child,
    DomainError,
    FamilyProfile,
    QuestionNotFoundError,
    QuestionsPendingError,
    Reminder,
    ReminderStatus,
    Schedule,
    WrongAnswerError,
    check_weekend_recommendation,
    weekend_of,
)
from airang.store import Store
from airang.tools.crowd import CrowdResult, CrowdStatus
from airang.tools.weather import WeatherResult, WeatherStatus
from tests.test_agent import FakeChatModel, _deps
from tests.test_assistant_tools import _tools

NOW = datetime(2026, 12, 9, 20, 5, tzinfo=KST)
LATER = datetime(2026, 12, 9, 21, 0, tzinfo=KST)
PLACES = ("서울숲", "어린이대공원", "국립중앙박물관")


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _three_proposals():
    return AIMessage(content="", tool_calls=[
        {"name": "propose_candidate",
         "args": {"place_name": name, "source": "부모", "message": f"{name}을 후보에 넣을까요?"},
         "id": f"call_{index}"}
        for index, name in enumerate(PLACES)])


def _final_judgement():
    return AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "답변", "reason": "부모가 세 곳에 모두 답했다", "message": "세 곳을 후보에 넣었어요."},
         "id": "call_judgement"}])


def _model_for(thread_id, step):
    if step == "start":
        return FakeChatModel(responses=[_three_proposals()])
    return FakeChatModel(responses=[_final_judgement()])


def _assistant(tmp_path, model_for=_model_for, callbacks=()):
    checkpointer = SqliteSaver(sqlite3.connect(tmp_path / "checkpoints.db", check_same_thread=False))
    settings = Settings(seoul_api_key="test-key", AIRANG_RUNS_DIR=tmp_path / "runs")
    return Assistant(_deps(tmp_path, settings), checkpointer, model_for, callbacks)


def _started(tmp_path):
    assistant = _assistant(tmp_path)
    result = assistant.start("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, "thread-1")
    questions = sorted(result.questions, key=lambda it: it.approval_id)
    return assistant, result, questions


def test_비서가_세_곳을_한_번에_물으면_질문_세_개로_멈추고_세_곳_모두_제안됨으로_남는다(tmp_path):
    assistant, result, questions = _started(tmp_path)

    store = _deps(tmp_path).store
    assert sorted(it.place_name for it in questions) == sorted(PLACES)
    assert all(store.get_candidate(it).status == CandidateStatus.PROPOSED for it in PLACES)


def test_비서가_여러_곳을_한_번에_물으면_질문은_비서가_부른_순서대로_번호가_매겨진다(tmp_path):
    for attempt in range(10):
        folder = tmp_path / str(attempt)
        folder.mkdir()
        result = _assistant(folder).start("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, "thread-1")

        assert [it.place_name for it in result.questions] == list(PLACES)
        assert [it.approval_id for it in result.questions] == sorted(it.approval_id for it in result.questions)


def test_첫_질문에_추가를_누르면_그_장소만_추가되고_나머지_두_질문은_계속_기다린다(tmp_path):
    assistant, result, questions = _started(tmp_path)
    first = questions[0]

    assistant.answer(first.approval_id, Answer.ADD, LATER)

    store = _deps(tmp_path).store
    statuses = {it: store.get_candidate(it).status for it in PLACES}
    assert statuses[first.place_name] == CandidateStatus.ADDED
    assert [it for it, status in statuses.items() if status == CandidateStatus.PROPOSED] == \
        [it for it in PLACES if it != first.place_name]
    open_ids = sorted(it.approval_id for it in assistant.open_questions(LATER))
    assert open_ids == [it.approval_id for it in questions[1:]]


def test_남은_질문에_모두_답하면_열린_질문이_없고_판단이_나온다(tmp_path):
    assistant, result, questions = _started(tmp_path)

    results = [assistant.answer(it.approval_id, Answer.ADD, LATER) for it in questions]

    assert assistant.open_questions(LATER) == []
    assert results[-1].judgement is not None


def test_프로그램을_다시_만들어도_같은_체크포인트_파일로_멈춘_지점부터_이어진다(tmp_path):
    _, _, questions = _started(tmp_path)
    restarted = _assistant(tmp_path)

    restarted.answer(questions[0].approval_id, Answer.ADD, LATER)

    store = _deps(tmp_path).store
    assert store.get_candidate(questions[0].place_name).status == CandidateStatus.ADDED


PROFILE = FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True)
SATURDAY = date(2026, 12, 12)


def _proposal(place_name):
    return AIMessage(content="", tool_calls=[
        {"name": "propose_candidate",
         "args": {"place_name": place_name, "source": "부모", "message": f"{place_name}을 후보에 넣을까요?"},
         "id": "call_proposal"}])


def _departure(place_name, crowd_level=None, departure_at="2026-12-12 09:20", arrival="2026-12-12 10:00"):
    return AIMessage(content="", tool_calls=[
        {"name": "schedule_departure",
         "args": {"place_name": place_name, "arrival": arrival, "departure_at": departure_at,
                  "message": f"토요일 10시에 {place_name} 어때요?",
                  "evidence": [{"place": place_name, "crowd_level": crowd_level}]},
         "id": "call_departure"}])


def _blocked_then_judgement(call):
    return lambda thread_id, step: FakeChatModel(responses=[call, _final_judgement()])


def _start(tmp_path, call, thread_id="thread-1"):
    return _assistant(tmp_path, _blocked_then_judgement(call)).start("주말 계획 세워 줘", NOW, thread_id)


def _tool_results(result):
    return " ".join(str(it.content) for it in result.messages if isinstance(it, ToolMessage))


def _never_again(candidate):
    candidate.never_again()


def _added(candidate):
    approval = ApprovalRequest.for_candidate(candidate.name, NOW, Schedule())
    approval.approve(NOW)
    candidate.add(approval)


def _passed(candidate):
    candidate.pass_until(datetime(2026, 12, 16, 20, 0, tzinfo=KST))


@pytest.mark.parametrize("change, reason", [
    (_never_again, "다시 보지 않기로 한 장소"),
    (_added, "이미 후보인 장소"),
    (_passed, "지금은 묻지 않는 장소"),
])
def test_물을_수_없는_장소는_후보_질문으로_보이지_않고_비서에게_이유를_돌려준다(tmp_path, change, reason):
    store = _deps(tmp_path).store
    candidate = store.propose("서울숲", "부모")
    change(candidate)
    store.save_candidate(candidate)

    result = _start(tmp_path, _proposal("서울숲"))

    assert result.questions == ()
    assert reason in _tool_results(result)


def test_답을_기다리는_장소를_다시_물으면_질문으로_보이지_않고_비서에게_이유를_돌려준다(tmp_path):
    _started(tmp_path)

    result = _start(tmp_path, _proposal("서울숲"), thread_id="thread-2")

    assert result.questions == ()
    assert "이미 답을 기다리는 장소" in _tool_results(result)


def test_바쁜_주말의_추천은_질문으로_보이지_않고_비서에게_침묵_이유를_돌려준다(tmp_path):
    store = _deps(tmp_path).store
    store.save_profile(PROFILE)
    store.mark_weekend_busy(SATURDAY)

    result = _start(tmp_path, _departure("서울숲"))

    reason = check_weekend_recommendation(weekend_of(SATURDAY), "서울숲", time(10, 0), {SATURDAY}, []).reason
    assert result.questions == ()
    assert reason in _tool_results(result)
    assert store.sent_recommendations(weekend_of(SATURDAY)) == []


def test_출발_시각이_지난_추천은_질문으로_보이지_않고_비서에게_이유를_돌려준다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)

    result = _start(tmp_path, _departure("서울숲", departure_at="2026-12-09 19:00"))

    assert result.questions == ()
    assert "출발 시각이 이미 지났습니다" in _tool_results(result)


@pytest.mark.parametrize("departure_at, arrival", [
    ("12/19 09:20", "2026-12-12 10:00"),
    ("2026-12-12 09:20", "12/19 10:00"),
], ids=["출발 시각 형식 오류", "도착 시각 형식 오류"])
def test_시각_형식이_틀린_추천은_질문으로_보이지_않고_비서에게_형식_오류를_돌려준다(tmp_path, departure_at, arrival):
    _deps(tmp_path).store.save_profile(PROFILE)

    result = _start(tmp_path, _departure("서울숲", departure_at=departure_at, arrival=arrival))

    assert result.questions == ()
    assert "코드 검사로 묻지 않음: 날짜·시각 형식 오류" in _tool_results(result)
    assert result.judgement.message == "세 곳을 후보에 넣었어요."


def test_시각_형식이_틀린_추천과_같은_턴의_후보_질문은_그대로_묻는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    calls = _departure("서울숲", departure_at="12/19 09:20").tool_calls + _proposal("어린이대공원").tool_calls

    result = _start(tmp_path, AIMessage(content="", tool_calls=calls))

    assert [it.place_name for it in result.questions] == ["어린이대공원"]
    assert "코드 검사로 묻지 않음: 날짜·시각 형식 오류" in _tool_results(result)


def test_혼잡도_도구_결과_없이_혼잡도_근거를_단_추천은_혼잡도_정보가_없다는_문장을_붙여_묻는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)

    result = _start(tmp_path, _departure("서울숲", crowd_level="여유"))

    assert len(result.questions) == 1
    assert result.questions[0].message.split("\n")[0].endswith("서울숲은 혼잡도 정보가 없어요.")


def test_비서가_날씨를_확인한_뒤_묻는_출발_추천_카드에는_도착_시각의_기온과_강수_확률_줄이_붙는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    (tmp_path / "weather").mkdir()
    (tmp_path / "weather" / "37.54_127.04.json").write_text(json.dumps({"hourly": {
        "time": ["2026-12-12T09:00", "2026-12-12T10:00"],
        "temperature_2m": [1.5, 3.2],
        "precipitation_probability": [10, 20],
        "precipitation": [0.0, 0.1],
    }}), encoding="utf-8")
    weather = AIMessage(content="", tool_calls=[
        {"name": "check_weather", "args": {"latitude": 37.54, "longitude": 127.04, "arrival": "2026-12-12 10:00"},
         "id": "call_weather"}])
    def model_for(thread_id, step):
        return FakeChatModel(responses=[weather, _departure("서울숲"), _final_judgement()])

    result = _assistant(tmp_path, model_for).start("주말 계획 세워 줘", NOW, "thread-1")

    assert len(result.questions) == 1
    assert "날씨 3.2℃ · 강수 20%" in result.questions[0].message.split("\n")


def test_질문으로_보인_추천은_보낸_추천으로_기록된다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)

    _start(tmp_path, _departure("서울숲"))

    assert len(_deps(tmp_path).store.sent_recommendations(weekend_of(SATURDAY))) == 1


QUESTION_EXPIRES = datetime(2026, 12, 16, 20, 0, tzinfo=KST)


def test_만료된_질문에_답하면_실행하지_않는다_만료_직전의_추가는_실행된다(tmp_path):
    assistant, _, questions = _started(tmp_path)
    first = questions[0]

    assistant.answer(first.approval_id, Answer.ADD, datetime(2026, 12, 16, 19, 59, tzinfo=KST))

    assert _deps(tmp_path).store.get_candidate(first.place_name).status == CandidateStatus.ADDED


def test_만료된_질문에_답하면_실행하지_않는다_만료_시각의_추가는_후보를_바꾸지_않는다(tmp_path):
    assistant, _, questions = _started(tmp_path)
    first = questions[0]

    with pytest.raises(ApprovalExpiredError):
        assistant.answer(first.approval_id, Answer.ADD, QUESTION_EXPIRES)

    assert _deps(tmp_path).store.get_candidate(first.place_name).status == CandidateStatus.PROPOSED


def test_만료된_질문에_답하면_실행하지_않는다_출발_시각에_누른_등록은_이미_지난_시각이라고_알린다(tmp_path):
    store = _deps(tmp_path).store
    store.save_profile(PROFILE)
    assistant = _assistant(tmp_path, _blocked_then_judgement(
        _departure("서울숲", departure_at="2026-12-12 10:20", arrival="2026-12-12 11:00")))
    question = assistant.start("주말 계획 세워 줘", NOW, "thread-1").questions[0]

    with pytest.raises(ApprovalExpiredError, match="^이미 지난 시각입니다.$"):
        assistant.answer(question.approval_id, Answer.REGISTER, datetime(2026, 12, 12, 10, 20, tzinfo=KST))

    assert store.list_scheduled_reminders() == []


def test_없는_질문에_답하면_도메인_오류로_없는_질문이라고_알린다(tmp_path):
    assistant, _, _ = _started(tmp_path)

    with pytest.raises(QuestionNotFoundError, match="^없는 질문입니다: 9999$") as error:
        assistant.answer(9999, Answer.ADD, LATER)

    assert isinstance(error.value, DomainError)


def test_질문_종류에_맞지_않는_버튼은_받지_않는다(tmp_path):
    assistant, _, questions = _started(tmp_path)
    first = questions[0]

    with pytest.raises(WrongAnswerError):
        assistant.answer(first.approval_id, Answer.REGISTER, LATER)

    store = _deps(tmp_path).store
    assert store.get_approval(first.approval_id).status == ApprovalStatus.PENDING
    assert store.get_candidate(first.place_name).status == CandidateStatus.PROPOSED


def _rejected(tmp_path, answer):
    assistant, _, questions = _started(tmp_path)
    question = next(it for it in questions if it.place_name == "서울숲")
    assistant.answer(question.approval_id, answer, LATER)
    return _deps(tmp_path).store


@pytest.mark.parametrize("moment, askable", [
    (datetime(2026, 12, 16, 19, 59, tzinfo=KST), False),
    (datetime(2026, 12, 16, 20, 0, tzinfo=KST), True),
], ids=["다음 탐색 직전은 묻지 않는다", "다음 탐색 시각부터 다시 묻는다"])
def test_이번엔_패스를_누르면_다음_탐색_예정_시각까지_그_장소를_묻지_않는다(tmp_path, moment, askable):
    store = _rejected(tmp_path, Answer.PASS)

    assert store.get_candidate("서울숲").is_askable(moment) is askable


def test_다시_보지_않기를_누르면_해가_바뀌어도_그_장소를_묻지_않는다(tmp_path):
    store = _rejected(tmp_path, Answer.NEVER)

    assert store.get_candidate("서울숲").is_askable(datetime(2027, 6, 1, 20, 0, tzinfo=KST)) is False


@pytest.mark.parametrize("answer, memory", [
    (Answer.PASS, "서울숲은 이번엔 패스"),
    (Answer.NEVER, "서울숲은 다시 보지 않기"),
])
def test_거절하면_기억에_장소와_누른_버튼을_문장으로_남긴다(tmp_path, answer, memory):
    store = _rejected(tmp_path, answer)

    assert memory in store.list_memories()


@pytest.mark.parametrize("answer", [Answer.PASS, Answer.NEVER])
def test_거절한_장소는_후보로_추가되지_않는다(tmp_path, answer):
    store = _rejected(tmp_path, answer)

    assert store.get_candidate("서울숲").status != CandidateStatus.ADDED


def _skip_saving_reminder(monkeypatch):
    monkeypatch.setattr(Store, "save_reminder", lambda self, reminder: None)


def _departure_question(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    assistant = _assistant(tmp_path, _blocked_then_judgement(_departure("서울숲")))
    return assistant, assistant.start("주말 계획 세워 줘", NOW, "thread-1").questions[0]


def _candidate_question(tmp_path):
    assistant, _, questions = _started(tmp_path)
    return assistant, questions[0]


@pytest.mark.parametrize("ask, answer, saves_reminder, completed, reason", [
    (_departure_question, Answer.REGISTER, True, True, None),
    (_departure_question, Answer.REGISTER, False, False, "추천을 승인했는데 출발 알림이 등록되지 않았습니다."),
    (_candidate_question, Answer.ADD, False, True, None),
    (_departure_question, Answer.PASS, False, True, None),
], ids=["출발 알림이 저장되면 완료다", "출발 알림이 저장되지 않으면 미완료다",
        "추천이 아닌 승인은 알림이 없어도 완료다", "추천을 거절하면 알림이 없어도 완료다"])
def test_추천을_승인했는데_출발_알림이_저장되지_않으면_그_단계는_미완료다(tmp_path, monkeypatch, ask, answer,
                                                         saves_reminder, completed, reason):
    assistant, question = ask(tmp_path)
    if not saves_reminder:
        _skip_saving_reminder(monkeypatch)

    result = assistant.answer(question.approval_id, answer, LATER)

    assert (result.completed, result.incomplete_reason) == (completed, reason)


DEPARTURE_AT = datetime(2026, 12, 12, 10, 20, tzinfo=KST)


def _scheduled_departure(tmp_path):
    store = _deps(tmp_path).store
    candidate = store.propose("서울숲", "부모")
    _added(candidate)
    store.save_candidate(candidate)
    approval = ApprovalRequest.for_departure("서울숲", DEPARTURE_AT, NOW)
    approval.approve(NOW)
    store.save_reminder(Reminder.schedule(approval))
    return _assistant(tmp_path)


def test_출발_시각_전에는_출발_알림을_돌려주지_않는다(tmp_path):
    assistant = _scheduled_departure(tmp_path)

    assert assistant.due_reminders(datetime(2026, 12, 12, 10, 19, tzinfo=KST)) == []


def test_출발_시각이_된_출발_알림은_한_번만_돌려주고_보냄으로_바꾼다(tmp_path):
    assistant = _scheduled_departure(tmp_path)

    first = assistant.due_reminders(DEPARTURE_AT)
    second = assistant.due_reminders(DEPARTURE_AT)

    assert [(it.place_key, it.status) for it in first] == [("서울숲", ReminderStatus.SENT)]
    assert second == []


@pytest.mark.parametrize("moment, recommendable", [
    (datetime(2027, 1, 11, 10, 19, tzinfo=KST), False),
    (datetime(2027, 1, 11, 10, 20, tzinfo=KST), True),
], ids=["출발 30일이 지나기 전은 추천하지 않는다", "출발 30일이 지나면 다시 추천한다"])
def test_출발_알림을_보낸_장소는_출발_시각부터_30일_동안_추천하지_않는다(tmp_path, moment, recommendable):
    assistant = _scheduled_departure(tmp_path)

    assistant.due_reminders(DEPARTURE_AT)

    assert _deps(tmp_path).store.get_candidate("서울숲").is_recommendable(moment) is recommendable


@pytest.mark.parametrize("moment, askable", [
    (datetime(2027, 1, 11, 9, 19, tzinfo=KST), False),
    (datetime(2027, 1, 11, 9, 20, tzinfo=KST), True),
], ids=["출발 30일이 지나기 전은 묻지 않는다", "출발 30일이 지나면 다시 묻는다"])
def test_후보가_없던_장소로_출발_알림을_보내면_출발_시각부터_30일_동안_그_장소를_묻지_않는다(tmp_path, moment, askable):
    assistant, question = _departure_question(tmp_path)
    assistant.answer(question.approval_id, Answer.REGISTER, LATER)

    assistant.due_reminders(datetime(2026, 12, 12, 9, 20, tzinfo=KST))

    assert _deps(tmp_path).store.get_candidate("서울숲").is_askable(moment) is askable


RECOMMEND_AT = datetime(2026, 12, 12, 8, 0, tzinfo=KST)


def _recording_assistant(tmp_path):
    steps = []

    def model_for(thread_id, step):
        steps.append((thread_id, step))
        return FakeChatModel(responses=[_final_judgement()])

    return _assistant(tmp_path, model_for), steps


def _without_profile(store):
    pass


def _notifications_off(store):
    store.save_profile(PROFILE)
    store.save_schedule(Schedule(notifications_on=False))


@pytest.mark.parametrize("arrange, reason", [
    (_without_profile, "가족 프로필이 없습니다."),
    (_notifications_off, "알림이 꺼져 있습니다."),
], ids=["프로필이 없으면 부르지 않는다", "알림이 꺼져 있으면 부르지 않는다"])
def test_예약_실행은_프로필이_없거나_알림이_꺼져_있으면_비서를_부르지_않고_이유를_남긴다(tmp_path, arrange, reason):
    arrange(_deps(tmp_path).store)
    assistant, steps = _recording_assistant(tmp_path)

    result = assistant.scheduled("recommend", RECOMMEND_AT)

    assert steps == []
    assert result.stopped_reason == reason


def test_예약_실행이_막히지_않으면_추천_시각_문장으로_비서를_부르고_시각과_종류로_실행_ID를_정한다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    assistant, _ = _recording_assistant(tmp_path)

    result = assistant.scheduled("recommend", RECOMMEND_AT)

    assert result.thread_id == "20261212-0800-recommend"
    assert RECOMMEND_MESSAGE in str(result.messages[0].content)


@pytest.mark.parametrize("existing, expected", [
    ((), "20261212-0800-recommend"),
    (("20261212-0800-recommend",), "20261212-0800-recommend-2"),
    (("20261212-0800-recommend", "20261212-0800-recommend-2"), "20261212-0800-recommend-3"),
], ids=["처음이면 시각과 종류만 쓴다", "이미 있으면 -2를 붙인다", "-2도 있으면 -3을 붙인다"])
def test_같은_실행_ID가_이미_있으면_뒤에_번호를_붙인다(tmp_path, existing, expected):
    assistant, _ = _recording_assistant(tmp_path)
    for it in existing:
        assistant.start("주말 계획 세워 줘", RECOMMEND_AT, it)

    assert assistant.new_thread_id(RECOMMEND_AT, "recommend") == expected


FIRST_MESSAGE = "주변에 아이랑 갈 만한 곳 있어?"
SECOND_MESSAGE = "그중에 실내인 곳만 알려 줘"


class _ReceivingModel(FakeChatModel):
    received: list = []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(list(messages))
        return super()._generate(messages, stop, run_manager, **kwargs)


def _two_turns(tmp_path):
    steps = []
    models = {}

    def model_for(thread_id, step):
        steps.append(step)
        models[step] = _ReceivingModel(responses=[_final_judgement()])
        return models[step]

    assistant = _assistant(tmp_path, model_for)
    first = assistant.say(FIRST_MESSAGE, NOW, "thread-chat")
    second = assistant.say(SECOND_MESSAGE, LATER, "thread-chat")
    received = {step: model.received for step, model in models.items()}
    return steps, received, first, second


def _texts(messages):
    return " ".join(str(it.content) for it in messages)


def test_같은_대화에_이어_보낸_메시지는_앞_대화의_부모_메시지를_모델에_함께_넘긴다(tmp_path):
    _, received, _, _ = _two_turns(tmp_path)

    assert FIRST_MESSAGE in _texts(received["turn-2"][0])
    assert SECOND_MESSAGE in _texts(received["turn-2"][0])


def test_같은_대화에_이어_보낸_메시지는_단계_이름을_turn_1_turn_2로_나눈다(tmp_path):
    steps, _, _, _ = _two_turns(tmp_path)

    assert steps == ["turn-1", "turn-2"]


def test_이어_보낸_메시지의_결과에는_앞_대화의_부모_메시지가_들어_있지_않다(tmp_path):
    _, _, _, second = _two_turns(tmp_path)

    assert SECOND_MESSAGE in _texts(second.messages)
    assert FIRST_MESSAGE not in _texts(second.messages)


def test_같은_대화의_메시지마다_실행_기록이_따로_남는다(tmp_path):
    _, _, first, second = _two_turns(tmp_path)

    runs = tmp_path / "runs"
    assert (runs / "thread-chat-turn-1.md").exists()
    assert (runs / "thread-chat-turn-2.md").exists()
    assert (first.run_file, second.run_file) == (runs / "thread-chat-turn-1.md", runs / "thread-chat-turn-2.md")


ASKED = "thread-asked"
SECOND_ASKED = "thread-second-asked"
QUIET = "thread-quiet"
ASKED_PLACES = {ASKED: "서울숲", SECOND_ASKED: "어린이대공원"}


def _asking_assistant(tmp_path):
    steps = []

    def model_for(thread_id, step):
        steps.append((thread_id, step))
        if step == "turn-1" and thread_id in ASKED_PLACES:
            return FakeChatModel(responses=[_proposal(ASKED_PLACES[thread_id])])
        return FakeChatModel(responses=[_final_judgement()])

    return _assistant(tmp_path, model_for), steps


def _ask(assistant, thread_id):
    return assistant.say("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, thread_id).questions[0]


def test_대화에_답을_기다리는_질문이_있으면_새_메시지를_비서에게_넘기지_않고_먼저_답하라고_알린다(tmp_path):
    assistant, steps = _asking_assistant(tmp_path)
    _ask(assistant, ASKED)

    with pytest.raises(QuestionsPendingError, match=r"^먼저 \[질문 1\]에 답해 주세요\.$"):
        assistant.say("다른 곳도 알려 줘", datetime(2026, 12, 16, 19, 59, tzinfo=KST), ASKED)

    assert steps == [(ASKED, "turn-1")]


def _expired(assistant):
    _ask(assistant, ASKED)
    return ASKED, QUESTION_EXPIRES


def _asked_in_other_conversation(assistant):
    _ask(assistant, ASKED)
    return QUIET, LATER


def _answered(assistant):
    question = _ask(assistant, ASKED)
    assistant.answer(question.approval_id, Answer.ADD, LATER)
    return ASKED, LATER


@pytest.mark.parametrize("arrange", [_expired, _asked_in_other_conversation, _answered],
                         ids=["만료된 질문은 막지 않는다", "다른 대화의 질문은 막지 않는다", "답한 질문은 막지 않는다"])
def test_만료됐거나_다른_대화의_질문이거나_답한_질문이면_새_메시지를_비서에게_넘긴다(tmp_path, arrange):
    assistant, steps = _asking_assistant(tmp_path)
    thread_id, moment = arrange(assistant)

    result = assistant.say("다른 곳도 알려 줘", moment, thread_id)

    assert steps[-1] == (thread_id, result.step)


def test_열린_질문은_대화를_주면_그_대화의_질문만_주지_않으면_전부_돌려준다(tmp_path):
    assistant, _ = _asking_assistant(tmp_path)
    first = _ask(assistant, ASKED)
    second = _ask(assistant, SECOND_ASKED)

    assert [it.approval_id for it in assistant.open_questions(LATER, ASKED)] == [first.approval_id]
    assert [it.approval_id for it in assistant.open_questions(LATER)] == [first.approval_id, second.approval_id]


class _ToolNames(BaseCallbackHandler):
    def __init__(self):
        self.names = []

    def on_tool_start(self, serialized, input_str, **kwargs):
        self.names.append(serialized["name"])


def _listing_candidates(thread_id, step):
    return FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "list_candidates", "args": {}, "id": "call_list"}]),
        _final_judgement()])


@pytest.mark.parametrize("send", [Assistant.start, Assistant.say], ids=["start", "say"])
def test_비서가_도구를_실행할_때마다_넘겨받은_콜백에_도구_이름을_알린다(tmp_path, send):
    tool_names = _ToolNames()
    assistant = _assistant(tmp_path, _listing_candidates, callbacks=[tool_names])

    send(assistant, "후보 목록 알려 줘", NOW, "thread-1")

    assert "list_candidates" in tool_names.names


def test_승인으로_멈춘_도구는_콜백에_알리지_않고_승인한_뒤_실행될_때_알린다(tmp_path):
    tool_names = _ToolNames()
    assistant = _assistant(tmp_path, callbacks=[tool_names])
    question = assistant.start("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, "thread-1").questions[0]
    announced_while_waiting = "propose_candidate" in tool_names.names

    assistant.answer(question.approval_id, Answer.ADD, LATER)

    assert (announced_while_waiting, "propose_candidate" in tool_names.names) == (False, True)


BLOG_QUERY = "판교 키즈카페"
EXAMPLE_LINK = "https://example.com/airang/"


def _blog_search():
    return AIMessage(content="", tool_calls=[
        {"name": "search_blog_posts", "args": {"query": BLOG_QUERY}, "id": "call_blog"}])


def _blog_searching(searches):
    def model_for(thread_id, step):
        if searches(step):
            return FakeChatModel(responses=[_blog_search(), _final_judgement()])
        if step == "start":
            return FakeChatModel(responses=[_proposal("서울숲")])
        return FakeChatModel(responses=[_final_judgement()])
    return model_for


def _searched(tmp_path):
    assistant = _assistant(tmp_path, _blog_searching(lambda it: it == "turn-1"))
    first = assistant.say("판교 키즈카페 찾아 줘", NOW, "thread-blog")
    second = assistant.say("고마워", LATER, "thread-blog")
    return first, second


def test_블로그_검색은_비서에게_글_제목과_링크를_넘기지_않는다(tmp_path):
    first, _ = _searched(tmp_path)

    texts = _texts(first.messages)
    assert f"[예시] {BLOG_QUERY} 후기 1" not in texts
    assert EXAMPLE_LINK not in texts


def test_블로그_검색은_비서에게_글_수를_알리지_않고_정해진_문장만_돌려준다(tmp_path):
    first, _ = _searched(tmp_path)

    notices = [str(it.content) for it in first.messages
               if isinstance(it, ToolMessage) and it.name == "search_blog_posts"]
    assert len(notices) == 1
    assert notices == [BLOG_NOTICE]


def test_블로그_검색_결과는_그_단계의_결과로_부모에게_돌아간다(tmp_path):
    first, _ = _searched(tmp_path)

    assert [(it.query, len(it.posts)) for it in first.blog_results] == [(BLOG_QUERY, 1)]


def test_블로그_검색_결과는_같은_대화의_다음_메시지_결과에_다시_들어가지_않는다(tmp_path):
    _, second = _searched(tmp_path)

    assert second.blog_results == ()


def test_질문에_답해_이어진_단계에서_검색한_블로그_결과는_그_답의_결과로_돌아간다(tmp_path):
    assistant = _assistant(tmp_path, _blog_searching(lambda it: it.startswith("answer-")))
    question = assistant.start("주말 계획 세워 줘", NOW, "thread-1").questions[0]

    result = assistant.answer(question.approval_id, Answer.ADD, LATER)

    assert [(it.query, len(it.posts)) for it in result.blog_results] == [(BLOG_QUERY, 1)]


SEARCH_AT = datetime(2026, 12, 9, 20, 0, tzinfo=KST)


def _proposing_assistant(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    return _assistant(tmp_path, _blocked_then_judgement(_proposal("서울숲")))


def test_정기_탐색에서_비서가_후보를_물으면_질문으로_보이지_않고_비서에게_이유를_돌려준다(tmp_path):
    assistant = _proposing_assistant(tmp_path)

    result = assistant.scheduled("search", SEARCH_AT)

    assert result.questions == ()
    assert "코드 검사로 묻지 않음: 정기 탐색에서는 후보를 묻지 않음" in _tool_results(result)


def test_정기_탐색에서_막힌_장소도_부모_메시지에서는_후보로_묻는다(tmp_path):
    assistant = _proposing_assistant(tmp_path)
    assistant.scheduled("search", SEARCH_AT)

    result = assistant.say("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, "thread-chat")

    assert [it.place_name for it in result.questions] == ["서울숲"]


@pytest.mark.parametrize(("message", "source"), [
    ("서울숲 가 보고 싶어", "부모"),
    ("주변에 갈 만한 곳을 후보로 물어봐 줘", "비서"),
])
def test_후보_출처는_비서가_적은_값과_상관없이_부모_메시지에_장소_이름이_있으면_부모_없으면_비서다(tmp_path, message, source):
    proposal = AIMessage(content="", tool_calls=[
        {"name": "propose_candidate",
         "args": {"place_name": "서울숲", "source": "https://blog.naver.com/x/1", "message": "서울숲을 후보에 넣을까요?"},
         "id": "call_proposal"}])
    assistant = _assistant(tmp_path, _blocked_then_judgement(proposal))

    result = assistant.say(message, NOW, "thread-chat")

    assert _deps(tmp_path).store.get_candidate("서울숲").source == source
    assert [it.source for it in result.questions] == [source]
    assert [it.source for it in assistant.open_questions(NOW)] == [source]


def test_후보_질문_도구_설명은_비서에게_블로그_링크를_출처로_적으라고_하지_않는다(tmp_path):
    tools, _, _ = _tools(tmp_path)

    assert "블로그 링크" not in tools["propose_candidate"].description


def test_출발_알림_질문은_추천_문장_아래에_출발과_도착_시각_줄을_붙인다(tmp_path):
    _, question = _departure_question(tmp_path)

    lines = question.message.split("\n")

    assert lines[0].startswith("토요일 10시에 서울숲 어때요?")
    assert "출발 12/12(토) 09:20 → 도착 10:00" in lines


ARRIVAL = datetime(2026, 12, 12, 10, 0, tzinfo=KST)
DEPARTURE = datetime(2026, 12, 12, 9, 20, tzinfo=KST)


def _weather(hour, temperature):
    return WeatherResult(37.54, 127.04, WeatherStatus.FOUND, hour=hour, temperature=temperature,
                         precipitation_probability=20, precipitation=0.0)


def test_출발_알림_근거_줄은_도착_시각의_날씨와_그_장소의_마지막_혼잡도_결과를_보인다():
    log = ToolLog(
        crowd=[CrowdResult("서울숲", CrowdStatus.NOT_COVERED, similar=("서울숲공원",)),
               CrowdResult("서울숲공원", CrowdStatus.FORECAST, official_name="서울숲공원", level="여유"),
               CrowdResult("어린이대공원", CrowdStatus.FORECAST, official_name="어린이대공원", level="붐빔")],
        weather=[_weather(ARRIVAL.replace(hour=9), -1.0), _weather(ARRIVAL, 0.6)])

    lines = departure_lines("서울숲", DEPARTURE, ARRIVAL, log)

    assert lines == ["출발 12/12(토) 09:20 → 도착 10:00", "날씨 0.6℃ · 강수 20%", "혼잡도 여유"]


@pytest.mark.parametrize("log, expected", [
    (ToolLog(crowd=[CrowdResult("서울숲공원", CrowdStatus.UNAVAILABLE, official_name="서울숲공원",
                                reason="SEOUL_API_KEY 없음")],
             weather=[WeatherResult(37.54, 127.04, WeatherStatus.UNAVAILABLE, reason="응답 없음")]),
     ["출발 12/12(토) 09:20 → 도착 10:00", "날씨 확인 불가: 응답 없음", "혼잡도 확인 불가: SEOUL_API_KEY 없음"]),
    (ToolLog(), ["출발 12/12(토) 09:20 → 도착 10:00"]),
], ids=["확인 불가", "조회 안 함"])
def test_출발_알림_근거_줄은_확인_불가_이유를_보이고_조회하지_않은_항목은_뺀다(log, expected):
    assert departure_lines("서울숲", DEPARTURE, ARRIVAL, log) == expected


def _alert(text="체육복", due_date="2026-12-22", weekly=False, alert_at=None):
    args = {"text": text, "due_date": due_date, "weekly": weekly, "message": f"{text} 알림을 등록할까요?"}
    if alert_at is not None:
        args["alert_at"] = alert_at
    return AIMessage(content="", tool_calls=[{"name": "schedule_alert", "args": args, "id": "call_alert"}])


@pytest.mark.parametrize("due_date, weekly, alert_at, line", [
    ("2026-12-22", False, None, "알림 12/21(월) 20:00"),
    ("2026-12-18", True, None, "알림 12/17(목) 20:00 · 매주"),
    ("2026-12-22", False, "2026-12-22 07:00", "알림 12/22(화) 07:00"),
], ids=["한 번 알림", "매주 알림", "부모가 말한 시각"])
def test_일정_알림_도구를_부르면_멈추고_비서_문장_아래에_알림_시각_줄을_붙인_일정_알림_질문을_만든다(tmp_path, due_date,
                                                                          weekly, alert_at, line):
    # act
    result = _start(tmp_path, _alert(due_date=due_date, weekly=weekly, alert_at=alert_at))

    # assert
    [question] = result.questions
    lines = question.message.split("\n")
    assert question.kind == ApprovalKind.SCHEDULE_ALERT
    assert question.place_name == "체육복"
    assert lines[0] == "체육복 알림을 등록할까요?"
    assert lines[-1] == line


def _nothing(tmp_path):
    pass


def _alert_pending(tmp_path):
    _start(tmp_path, _alert(), thread_id="thread-0")


def _alert_scheduled(tmp_path):
    store = _deps(tmp_path).store
    approval = ApprovalRequest.for_alert("체육복", date(2026, 12, 22), datetime(2026, 12, 21, 20, 0, tzinfo=KST), NOW)
    store.save_approval(approval)
    approval.approve(NOW)
    store.save_approval(approval)
    store.save_alert(Alert.schedule(approval, "체육복", date(2026, 12, 22), False))


@pytest.mark.parametrize("arrange, due_date, alert_at, reason", [
    (_nothing, "2026-12-09", None, "이미 지난 시각"),
    (_nothing, "2026-12-22", "2026-12-09 20:00", "이미 지난 시각"),
    (_alert_pending, "2026-12-22", None, "이미 답을 기다리는 알림"),
    (_alert_scheduled, "2026-12-22", None, "이미 등록된 알림"),
    (_nothing, "다음주", None, "날짜·시각 형식 오류"),
    (_nothing, "2026-12-22", "내일 아침", "날짜·시각 형식 오류"),
], ids=["지난 시각", "부모가 말한 시각이 지남", "대기 중", "예약됨", "형식 오류", "알림 시각 형식 오류"])
def test_알림_시각이_이미_지났거나_같은_알림을_기다리는_중이거나_이미_등록된_일정_알림은_묻지_않는다(tmp_path, arrange,
                                                                            due_date, alert_at, reason):
    # arrange
    arrange(tmp_path)

    # act
    result = _start(tmp_path, _alert(due_date=due_date, alert_at=alert_at))

    # assert
    assert result.questions == ()
    assert f"코드 검사로 묻지 않음: {reason}" in _tool_results(result)


ALERT_AT = datetime(2026, 12, 21, 20, 0, tzinfo=KST)


def _alert_question(tmp_path):
    def model_for(thread_id, step):
        if step == "start":
            return FakeChatModel(responses=[_alert(), _final_judgement()])
        return FakeChatModel(responses=[_final_judgement()])

    assistant = _assistant(tmp_path, model_for)
    return assistant, assistant.start("체육복 챙기라고 알려 줘", NOW, "thread-1").questions[0]


def test_일정_알림_질문에_등록하면_질문_때_정한_알림_시각으로_일정_알림이_저장된다(tmp_path):
    # arrange
    assistant, question = _alert_question(tmp_path)

    # act
    assistant.answer(question.approval_id, Answer.REGISTER, LATER)

    # assert
    [alert] = _deps(tmp_path).store.list_scheduled_alerts()
    assert (alert.text, alert.notify_at) == ("체육복", ALERT_AT)


def test_일정_알림_질문에_이번엔_패스하면_알림이_저장되지_않고_장소_후보와_기억도_생기지_않는다(tmp_path):
    # arrange
    assistant, question = _alert_question(tmp_path)

    # act
    assistant.answer(question.approval_id, Answer.PASS, LATER)

    # assert
    store = _deps(tmp_path).store
    assert store.list_scheduled_alerts() == []
    assert store.get_candidate("체육복") is None
    assert store.list_memories() == []


def test_알림_시각이_지난_뒤_일정_알림_질문에_등록하면_실행하지_않고_이미_지난_시각이라고_알린다(tmp_path):
    # arrange
    assistant, question = _alert_question(tmp_path)

    # act
    with pytest.raises(ApprovalExpiredError, match="^이미 지난 시각입니다.$"):
        assistant.answer(question.approval_id, Answer.REGISTER, ALERT_AT)

    # assert
    assert _deps(tmp_path).store.list_scheduled_alerts() == []


@pytest.mark.parametrize("saves_alert, completed, reason", [
    (True, True, None),
    (False, False, "일정 알림 등록을 승인했는데 알림이 등록되지 않았습니다."),
], ids=["일정 알림이 저장되면 완료다", "일정 알림이 저장되지 않으면 미완료다"])
def test_일정_알림_등록을_승인했는데_알림이_저장되지_않으면_그_단계는_미완료다(tmp_path, monkeypatch, saves_alert, completed,
                                                         reason):
    # arrange
    assistant, question = _alert_question(tmp_path)
    if not saves_alert:
        monkeypatch.setattr(Store, "save_alert", lambda self, alert: None)

    # act
    result = assistant.answer(question.approval_id, Answer.REGISTER, LATER)

    # assert
    assert (result.completed, result.incomplete_reason) == (completed, reason)


def test_일정_알림_질문에는_다시_보지_않기_버튼을_받지_않는다(tmp_path):
    # arrange
    assistant, question = _alert_question(tmp_path)

    # act
    with pytest.raises(WrongAnswerError):
        assistant.answer(question.approval_id, Answer.NEVER, LATER)

    # assert
    assert _deps(tmp_path).store.get_approval(question.approval_id).status == ApprovalStatus.PENDING


FIRE_AT = datetime(2026, 12, 17, 20, 0, tzinfo=KST)


def _scheduled_alert(tmp_path, weekly=False):
    store = _deps(tmp_path).store
    approval = ApprovalRequest.for_alert("체육복", date(2026, 12, 18), FIRE_AT, NOW)
    store.save_approval(approval)
    approval.approve(NOW)
    store.save_approval(approval)
    alert = Alert.schedule(approval, "체육복", date(2026, 12, 18), weekly)
    store.save_alert(alert)
    return store, alert


def test_일정_알림은_알림_시각_전에는_나오지_않고_시각이_되면_한_번만_나온다(tmp_path):
    # arrange
    _scheduled_alert(tmp_path)
    assistant = _assistant(tmp_path)

    # act
    before = assistant.due_alerts(datetime(2026, 12, 17, 19, 59, tzinfo=KST))
    first = assistant.due_alerts(FIRE_AT)
    second = assistant.due_alerts(FIRE_AT)

    # assert
    assert before == []
    assert [(it.text, it.notify_at) for it in first] == [("체육복", FIRE_AT)]
    assert second == []


def test_매주_일정_알림은_보낸_뒤_다음_주_같은_시각에_다시_나온다(tmp_path):
    # arrange
    _scheduled_alert(tmp_path, weekly=True)
    assistant = _assistant(tmp_path)
    next_week = datetime(2026, 12, 24, 20, 0, tzinfo=KST)

    # act
    first = assistant.due_alerts(FIRE_AT)
    again = assistant.due_alerts(FIRE_AT)
    next_time = assistant.due_alerts(next_week)

    # assert
    assert [(it.text, it.notify_at) for it in first] == [("체육복", FIRE_AT)]
    assert again == []
    assert [(it.text, it.notify_at) for it in next_time] == [("체육복", next_week)]


def test_일정_알림을_보내도_장소_후보와_다녀온_곳은_바뀌지_않고_알림_끔_상태에서도_나온다(tmp_path):
    # arrange
    store, _ = _scheduled_alert(tmp_path)
    store.save_schedule(Schedule(notifications_on=False))
    assistant = _assistant(tmp_path)

    # act
    shown = assistant.due_alerts(FIRE_AT)

    # assert
    assert [it.text for it in shown] == ["체육복"]
    assert store.get_candidate("체육복") is None


def test_멈춘_일정_알림은_알림_시각이_지나도_나오지_않는다(tmp_path):
    # arrange
    store, alert = _scheduled_alert(tmp_path, weekly=True)
    alert.stop()
    store.save_alert(alert)
    assistant = _assistant(tmp_path)

    # act
    shown = assistant.due_alerts(datetime(2026, 12, 24, 20, 0, tzinfo=KST))

    # assert
    assert shown == []


@pytest.mark.parametrize(("now", "expected"), [
    (datetime(2026, 12, 12, 8, 0, tzinfo=KST), ["recommend"]),
    (datetime(2026, 12, 12, 9, 0, tzinfo=KST), ["recommend"]),
    (datetime(2026, 12, 12, 9, 1, tzinfo=KST), []),
    (datetime(2026, 12, 12, 7, 59, tzinfo=KST), []),
    (datetime(2026, 12, 9, 20, 30, tzinfo=KST), ["search"]),
], ids=["예약 시각", "1시간 뒤", "1시간 1분 뒤", "1분 전", "탐색 예약 30분 뒤"])
def test_예약_시각이_지나고_1시간_안이면_그_종류가_돌_차례가_된다(tmp_path, now, expected):
    assistant = _assistant(tmp_path)

    assert assistant.due_runs(now) == expected


def test_한_번_돈_예약은_다시_켜도_돌지_않고_다음_주_같은_시각에_다시_돈다(tmp_path):
    assistant = _assistant(tmp_path)
    assistant.due_runs(RECOMMEND_AT)

    again = _assistant(tmp_path).due_runs(RECOMMEND_AT.replace(minute=30))
    next_week = _assistant(tmp_path).due_runs(datetime(2026, 12, 19, 8, 0, tzinfo=KST))

    assert (again, next_week) == ([], ["recommend"])


def test_바꾼_추천_요일과_시각으로_돌_차례를_정한다(tmp_path):
    _deps(tmp_path).store.save_schedule(Schedule(recommend_weekday=6, recommend_time=time(9, 0)))
    assistant = _assistant(tmp_path)

    saturday = assistant.due_runs(RECOMMEND_AT)
    sunday = assistant.due_runs(datetime(2026, 12, 13, 9, 0, tzinfo=KST))

    assert (saturday, sunday) == ([], ["recommend"])


@pytest.mark.parametrize(("arrange", "now", "expected"), [
    (_nothing, datetime(2026, 12, 21, 19, 0, tzinfo=KST), False),
    (_alert_scheduled, datetime(2026, 12, 21, 20, 0, tzinfo=KST), True),
    (_nothing, RECOMMEND_AT, True),
], ids=["할 일 없음", "때가 된 일정 알림", "돌 차례인 추천"])
def test_할_일_확인은_때가_된_알림이나_돌_차례인_예약이_있으면_참이고_기록을_남기지_않는다(tmp_path, arrange, now,
                                                                     expected):
    arrange(tmp_path)
    assistant = _assistant(tmp_path)

    first, second = assistant.has_due(now), assistant.has_due(now)

    assert (first, second) == (expected, expected)


@pytest.mark.parametrize(("children", "text", "asked"), [
    ((Child(2021, 6, "지우"),), "체육복", False),
    ((Child(2021, 6, "지우"),), "지우 체육복", True),
    ((Child(2021, 6, "지우"), Child(2024, 3, "서준")), "서준 체육복", True),
    ((Child(2021, 6),), "체육복", True),
], ids=["이름 없이 쓰면 묻지 않는다", "이름을 붙이면 묻는다", "둘 중 한 아이 이름", "이름이 저장되지 않은 프로필"])
def test_아이_이름이_저장된_프로필이면_일정_알림_항목_앞에_아이_이름이_있어야_묻는다(tmp_path, children, text, asked):
    _deps(tmp_path).store.save_profile(FamilyProfile(chat_id=1, children=children, region="성동구", has_car=True))

    result = _start(tmp_path, _alert(text=text))

    assert (len(result.questions) == 1) is asked
    if not asked:
        assert "코드 검사로 묻지 않음: 아이 이름 없음" in _tool_results(result)


def test_수요일_탐색_지시는_블로그를_찾기_전에_토요일_날씨를_먼저_보게_한다():
    assert "check_weather로 이번 토요일 12:00 날씨를 먼저 보고" in SEARCH_MESSAGE
    assert "날씨는 검색어를 정하는 데만 쓰고 답변에 적지 마세요" in SEARCH_MESSAGE


@pytest.mark.parametrize("message, expected", [
    ("서울숲은 산책하기 좋아요. 출발 알림을 등록할까요?", "서울숲은 산책하기 좋아요."),
    ("서울숲은 산책하기 좋아요. 알림 받으시겠어요?", "서울숲은 산책하기 좋아요."),
    ("토요일 10시에 서울숲 어때요?", "토요일 10시에 서울숲 어때요?"),
])
def test_출발_추천_카드_문장에서_등록이나_알림을_묻는_문장만_빼고_다른_문장은_그대로_둔다(tmp_path, message, expected):
    # arrange
    _deps(tmp_path).store.save_profile(PROFILE)
    call = _departure("서울숲")
    call.tool_calls[0]["args"]["message"] = message

    # act
    result = _start(tmp_path, call)

    # assert
    assert result.questions[0].message.split("\n")[0] == expected


def test_취소한_출발_알림은_출발_시각이_지나도_돌려주지_않는다(tmp_path):
    # arrange
    assistant = _scheduled_departure(tmp_path)
    store = _deps(tmp_path).store
    reminder = store.list_scheduled_reminders()[0]
    reminder.cancel()
    store.save_reminder(reminder)

    # act
    due = assistant.due_reminders(DEPARTURE_AT)

    # assert
    assert due == []
    assert assistant.has_due(DEPARTURE_AT) is False
