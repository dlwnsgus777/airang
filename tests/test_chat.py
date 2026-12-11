from datetime import datetime

import pytest
from langchain_core.messages import AIMessage

from airang.assistant.tools import TIME_FORMAT_ERROR
from airang.chat import ChatSession, ToolProgress
from airang.domain import KST, Answer, CandidateStatus, Reminder, WrongAnswerError
from tests.test_runner import NOW, PROFILE, _assistant, _departure, _proposal
from tests.test_agent import FakeChatModel, _deps

THREAD_ID = "20261209-2005-chat"


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _reply(message):
    return AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "답변", "reason": "부모의 말에 답했다", "message": message},
         "id": "call_judgement"}])


def _session(tmp_path, model_for=None, ask=None):
    shown = []

    def no_model(thread_id, step):
        raise AssertionError("비서를 부르면 안 된다")

    def no_question(question, later):
        raise AssertionError("질문을 물으면 안 된다")

    app = _assistant(tmp_path, model_for or no_model)
    return ChatSession(app, THREAD_ID, NOW, shown.append, ask or no_question), shown


def _proposing_model_for(thread_id, step):
    if step == "turn-1":
        return FakeChatModel(responses=[_proposal("서울숲")])
    if step.startswith("answer-"):
        return FakeChatModel(responses=[_reply("서울숲을 후보에 넣었어요.")])
    raise AssertionError(f"부르면 안 되는 단계: {step}")


def _asking(*answers):
    asked = []
    queue = list(answers)

    def ask(question, later):
        asked.append((question, later))
        return queue.pop(0)

    return ask, asked


def test_문장_입력은_같은_대화로_비서에게_넘기고_판단_메시지를_보여_준다(tmp_path):
    calls = []

    def model_for(thread_id, step):
        calls.append((thread_id, step))
        return FakeChatModel(responses=[_reply(f"{len(calls)}번째 답이에요.")])

    session, shown = _session(tmp_path, model_for)

    session.handle("이번 주말 어디 갈까?")
    session.handle("비 오면 실내로 알려 줘")

    assert calls == [(THREAD_ID, "turn-1"), (THREAD_ID, "turn-2")]
    assert "1번째 답이에요." in shown
    assert "2번째 답이에요." in shown


def test_빈_줄은_아무것도_하지_않는다(tmp_path):
    session, shown = _session(tmp_path)

    kept = session.handle("   ")

    assert kept is True
    assert shown == []


def test_quit은_대화를_끝낸다(tmp_path):
    session, shown = _session(tmp_path)

    assert session.handle("/quit") is False


@pytest.mark.parametrize("line", ["/hello", "/run foo"], ids=["없는 명령", "run의 없는 종류"])
def test_모르는_명령은_도움말을_안내한다(tmp_path, line):
    session, shown = _session(tmp_path)

    kept = session.handle(line)

    assert kept is True
    assert shown == ["모르는 명령입니다. /help를 입력해 보세요."]


def test_help는_명령_목록을_보여_준다(tmp_path):
    session, shown = _session(tmp_path)

    session.handle("/help")

    text = "\n".join(shown)
    assert all(it in text for it in ("/now", "/questions", "/run", "/tick", "/help", "/quit"))


@pytest.mark.parametrize(("tool_name", "line"), [
    ("search_blog_posts", "· 블로그 검색 중…"),
    ("unknown_tool", "· unknown_tool 중…"),
], ids=["표에 있는 도구는 한국어 이름", "표에 없는 도구는 도구 이름 그대로"])
def test_비서가_도구를_실행하면_진행_줄을_보여_준다(tool_name, line):
    shown = []

    ToolProgress(shown.append).on_tool_start({"name": tool_name}, "")

    assert shown == [line]


def test_대화에서_나온_질문은_나중에_없이_묻고_고른_버튼으로_바로_실행한다(tmp_path):
    ask, asked = _asking(Answer.ADD)
    session, shown = _session(tmp_path, _proposing_model_for, ask)

    kept = session.handle("서울숲 후보에 넣어 줘")

    assert kept is True
    assert [(question.place_name, later) for question, later in asked] == [("서울숲", False)]
    assert _deps(tmp_path).store.get_candidate("서울숲").status == CandidateStatus.ADDED
    assert "서울숲을 후보에 넣었어요." in shown


def test_대화_질문이_남은_채_문장을_입력하면_먼저_답하라고_알리고_그_질문을_다시_묻는다(tmp_path):
    ask, asked = _asking(None, None)
    session, shown = _session(tmp_path, _proposing_model_for, ask)
    session.handle("서울숲 후보에 넣어 줘")
    first = asked[0][0]

    kept = session.handle("다른 곳도 알려 줘")

    assert kept is True
    assert f"먼저 [질문 {first.approval_id}]에 답해 주세요." in shown
    assert [(question.approval_id, later) for question, later in asked] == \
        [(first.approval_id, False), (first.approval_id, False)]
    assert _deps(tmp_path).store.get_candidate("서울숲").status == CandidateStatus.PROPOSED


def test_도메인_규칙에_어긋나면_그_문장을_보여_주고_대화를_계속한다(tmp_path):
    ask, asked = _asking(Answer.REGISTER)
    session, shown = _session(tmp_path, _proposing_model_for, ask)

    kept = session.handle("서울숲 후보에 넣어 줘")

    question = asked[0][0]
    with pytest.raises(WrongAnswerError) as error:
        _assistant(tmp_path, _proposing_model_for).answer(question.approval_id, Answer.REGISTER, NOW)
    assert kept is True
    assert str(error.value) in shown


def _searching_model_for(thread_id, step):
    if step == "start":
        return FakeChatModel(responses=[_departure("서울숲")])
    if step.startswith("answer-"):
        return FakeChatModel(responses=[_reply("서울숲은 이번엔 넘길게요.")])
    raise AssertionError(f"부르면 안 되는 단계: {step}")


def _open_question_ids(tmp_path):
    return [it.approval_id for it in _assistant(tmp_path, _searching_model_for).open_questions(NOW)]


def _searched_later(tmp_path, *answers):
    _deps(tmp_path).store.save_profile(PROFILE)
    ask, asked = _asking(None, *answers)
    session, shown = _session(tmp_path, _searching_model_for, ask)
    session.handle("/run recommend")
    return session, shown, asked


def test_run의_질문은_나중에를_고를_수_있고_나중에를_고르면_질문이_열린_채_남는다(tmp_path):
    session, shown, asked = _searched_later(tmp_path)

    assert [(question.place_name, later) for question, later in asked] == [("서울숲", True)]
    assert _open_question_ids(tmp_path) == [asked[0][0].approval_id]


def test_questions는_열린_질문을_나중에를_더해_다시_묻고_고른_버튼으로_답한다(tmp_path):
    session, shown, asked = _searched_later(tmp_path, Answer.PASS)
    first = asked[0][0]

    kept = session.handle("/questions")

    assert kept is True
    assert [(question.approval_id, later) for question, later in asked] == \
        [(first.approval_id, True), (first.approval_id, True)]
    assert _open_question_ids(tmp_path) == []


def test_열린_질문이_없을_때_questions는_기다리는_질문이_없다고_알린다(tmp_path):
    session, shown = _session(tmp_path)

    kept = session.handle("/questions")

    assert kept is True
    assert shown == ["답을 기다리는 질문이 없습니다."]


def _scheduled_departure(tmp_path):
    _deps(tmp_path).store.save_reminder(
        Reminder("서울숲", datetime(2026, 12, 19, 10, 20, tzinfo=KST)))


@pytest.mark.parametrize(("now_text", "line"), [
    ("2026-12-19 10:19", "보낼 출발 알림이 없습니다."),
    ("2026-12-19 10:20", "[출발 알림] 서울숲 — 12-19 10:20 출발"),
], ids=["출발 시각 전이면 보낼 알림이 없다", "출발 시각이 되면 알림 줄을 보여 준다"])
def test_tick은_now로_옮긴_시각으로_보낼_출발_알림을_판단한다(tmp_path, now_text, line):
    _scheduled_departure(tmp_path)
    session, shown = _session(tmp_path)
    session.handle(f"/now {now_text}")

    kept = session.handle("/tick")

    assert kept is True
    assert shown[-1] == line


def test_now는_세션_시각을_바꾸고_요일과_함께_보여_준다(tmp_path):
    session, shown = _session(tmp_path)

    kept = session.handle("/now 2026-12-19 08:00")

    assert kept is True
    assert session.now == datetime(2026, 12, 19, 8, 0, tzinfo=KST)
    assert shown == ["지금: 2026-12-19 08:00 (토)"]


def test_now에_형식이_틀린_시각을_주면_형식_오류를_알리고_세션_시각은_그대로다(tmp_path):
    session, shown = _session(tmp_path)

    kept = session.handle("/now 내일")

    assert kept is True
    assert session.now == NOW
    assert shown == [TIME_FORMAT_ERROR]


def _blog_search(query):
    return AIMessage(content="", tool_calls=[
        {"name": "search_blog_posts", "args": {"query": query}, "id": "call_blog"}])


def test_대화에서_블로그_검색결과는_판단_메시지보다_먼저_출처_표시와_함께_보인다(tmp_path):
    def model_for(thread_id, step):
        return FakeChatModel(responses=[_blog_search("서울숲"), _reply("서울숲 후기를 찾아봤어요.")])

    session, shown = _session(tmp_path, model_for)

    session.handle("서울숲 후기 찾아 줘")

    blank = shown.index("")
    assert shown[0] == "[예시 데이터(재생 모드)] 서울숲"
    assert shown[1].startswith("1. ")
    assert shown[blank + 1] == "서울숲 후기를 찾아봤어요."


def test_블로그를_검색하지_않은_대화는_판단_메시지를_첫_줄로_보여_준다(tmp_path):
    session, shown = _session(tmp_path, lambda thread_id, step: FakeChatModel(responses=[_reply("좋아요.")]))

    session.handle("이번 주말 어디 갈까?")

    assert shown[0] == "좋아요."
    assert "" not in shown
