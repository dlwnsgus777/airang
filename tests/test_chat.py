from datetime import date, datetime, timedelta

import pytest
from langchain_core.exceptions import ModelError, ModelRateLimitError
from langchain_core.messages import AIMessage
from prompt_toolkit.utils import get_cwidth

from airang.assistant.questions import Question
from airang.chat import HELP, ChatSession, departure_alert_lines, schedule_alert_lines
from airang.chat_screen import ToolProgress, ask_profile, question_card, welcome_lines
from airang.config import Settings
from airang.domain import (
    KST,
    TIME_FORMAT_ERROR,
    Alert,
    Answer,
    ApprovalKind,
    CandidateStatus,
    Child,
    FamilyProfile,
    Reminder,
    WrongAnswerError,
)
from airang.tools.crowd import CrowdResult, CrowdStatus
from tests.test_agent import FakeChatModel, _deps
from tests.test_runner import NOW, PROFILE, _assistant, _departure, _proposal

THREAD_ID = "20261209-2005-chat"


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _reply(message):
    return AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "답변", "reason": "부모의 말에 답했다", "message": message},
         "id": "call_judgement"}])


def _session(tmp_path, model_for=None, ask=None, pick=None):
    shown = []

    def no_model(thread_id, step):
        raise AssertionError("비서를 부르면 안 된다")

    def no_question(question, later):
        raise AssertionError("질문을 물으면 안 된다")

    def no_list(questions, many, later):
        raise AssertionError("목록으로 물으면 안 된다")

    app = _assistant(tmp_path, model_for or no_model)
    return ChatSession(app, THREAD_ID, NOW, shown.append, ask or no_question, pick or no_list), shown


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


def test_지점_명령은_혼잡도를_볼_수_있는_곳을_모두_보이고_단어를_붙이면_그_단어가_든_지점만_보인다(tmp_path):
    session, shown = _session(tmp_path)

    session.handle("/지점")
    every = list(shown)
    shown.clear()
    session.handle("/지점 성수")
    some = list(shown)
    shown.clear()
    session.handle("/지점 없는곳")

    assert every[0] == "혼잡도를 볼 수 있는 곳 121곳"
    assert "성수카페거리" in ", ".join(every[1:])
    assert all(get_cwidth(it) <= 42 for it in every[1:])
    assert some == ["혼잡도를 볼 수 있는 곳 1곳", "성수카페거리"]
    assert shown == ['"없는곳"이 든 지점이 없습니다. /지점으로 전체 목록을 보세요.']


def test_help는_명령_목록을_보여_준다(tmp_path):
    session, shown = _session(tmp_path)

    session.handle("/help")

    text = "\n".join(shown)
    assert all(it in text for it in ("/now", "/questions", "/run", "/tick", "/지점", "/help", "/quit"))


@pytest.mark.parametrize(("tool_name", "line"), [
    ("search_blog_posts", "· 블로그 검색 중…"),
    ("schedule_alert", "· 일정 알림 등록 중…"),
    ("stop_alert", "· 일정 알림 멈춤 중…"),
    ("mark_never_again", "· 다시 보지 않기 저장 중…"),
    ("list_crowd_places", "· 혼잡도 지점 확인 중…"),
    ("update_profile", "· 가족 프로필 바꾸기 중…"),
    ("update_recommend_time", "· 추천 시각 바꾸기 중…"),
    ("unknown_tool", "· unknown_tool 중…"),
], ids=["표에 있는 도구는 한국어 이름", "일정 알림 등록 도구는 한국어 이름",
        "일정 알림 멈춤 도구는 한국어 이름", "다시 보지 않기 도구는 한국어 이름",
        "혼잡도 지점 목록 도구는 한국어 이름", "프로필 바꾸기 도구는 한국어 이름",
        "추천 시각 바꾸기 도구는 한국어 이름", "표에 없는 도구는 도구 이름 그대로"])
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
    assert "먼저 답을 기다리는 질문에 답해 주세요." in shown
    assert [(question.approval_id, later) for question, later in asked] == \
        [(first.approval_id, False), (first.approval_id, False)]
    assert _deps(tmp_path).store.get_candidate("서울숲").status == CandidateStatus.PROPOSED


def _calls(*calls):
    return AIMessage(content="", tool_calls=[{**it, "id": f"call_{index}"} for index, it in enumerate(calls)])


def _proposal_call(place_name):
    return {"name": "propose_candidate",
            "args": {"place_name": place_name, "source": "부모", "message": f"{place_name}을 후보에 넣을까요?"}}


def _departure_call(place_name):
    return {"name": "schedule_departure",
            "args": {"place_name": place_name, "arrival": "2026-12-12 10:00", "departure_at": "2026-12-12 09:20",
                     "message": f"토요일 10시에 {place_name} 어때요?", "evidence": [{"place": place_name}]}}


def _turn_model_for(*calls):
    def model_for(thread_id, step):
        if step in ("turn-1", "start"):
            return FakeChatModel(responses=[_calls(*calls)])
        return FakeChatModel(responses=[_reply("답을 반영했어요.")])

    return model_for


def _picking(*chosen):
    picked = []
    queue = list(chosen)

    def pick(questions, many, later):
        picked.append((sorted(it.place_name for it in questions), many, later))
        names = queue.pop(0)
        return None if names is None else [it for it in questions if it.place_name in names]

    return pick, picked


def test_후보_질문이_둘_이상이면_목록에서_고른_곳은_추가하고_나머지는_이번엔_패스한다(tmp_path):
    pick, picked = _picking(["서울숲"])
    session, shown = _session(tmp_path, _turn_model_for(_proposal_call("서울숲"), _proposal_call("어린이대공원")),
                              pick=pick)

    session.handle("서울숲이랑 어린이대공원 후보에 넣어 줘")

    store = _deps(tmp_path).store
    assert picked == [(["서울숲", "어린이대공원"], True, False)]
    assert store.get_candidate("서울숲").status == CandidateStatus.ADDED
    assert store.get_candidate("어린이대공원").status == CandidateStatus.PROPOSED
    assert "어린이대공원은 이번엔 패스" in store.list_memories()
    assert _assistant(tmp_path).open_questions(NOW) == []


@pytest.mark.parametrize(("chosen", "registered"), [
    (["어린이대공원"], ["어린이대공원"]),
    ([], []),
], ids=["한 곳을 고르면 그곳만 등록", "고르지 않으면 모두 이번엔 패스"])
def test_출발_알림_질문이_둘_이상이면_한_곳만_골라_등록하고_나머지는_이번엔_패스하며_고르지_않으면_모두_이번엔_패스한다(
        tmp_path, chosen, registered):
    _deps(tmp_path).store.save_profile(PROFILE)
    pick, picked = _picking(chosen)
    session, shown = _session(tmp_path, _turn_model_for(_departure_call("서울숲"), _departure_call("어린이대공원")),
                              pick=pick)

    session.handle("/run recommend")

    store = _deps(tmp_path).store
    assert picked == [(["서울숲", "어린이대공원"], False, True)]
    assert [it.place_key for it in store.list_scheduled_reminders()] == registered
    assert "서울숲은 이번엔 패스" in store.list_memories()
    assert _assistant(tmp_path).open_questions(NOW) == []


def test_같은_종류_질문이_하나뿐이면_목록_없이_카드로_묻는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    asked = []

    def ask(question, later):
        asked.append((question, later))
        return Answer.ADD if question.kind == ApprovalKind.CANDIDATE_ADD else Answer.REGISTER

    session, shown = _session(tmp_path, _turn_model_for(_proposal_call("서울숲"), _departure_call("어린이대공원")),
                              ask)

    session.handle("서울숲 후보에 넣고 이번 주말 추천해 줘")

    assert sorted(question.place_name for question, _ in asked) == ["서울숲", "어린이대공원"]
    assert _assistant(tmp_path).open_questions(NOW) == []


def test_목록에서_나중에를_고르면_그_질문들에_답하지_않고_남긴다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    pick, picked = _picking(None)
    session, shown = _session(tmp_path, _turn_model_for(_departure_call("서울숲"), _departure_call("어린이대공원")),
                              pick=pick)

    session.handle("/run recommend")

    assert sorted(it.place_name for it in _assistant(tmp_path).open_questions(NOW)) == ["서울숲", "어린이대공원"]
    assert _deps(tmp_path).store.list_scheduled_reminders() == []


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


def test_questions에서_출발_시각이_지난_출발_알림에_등록을_누르면_이미_지난_시각이라고_알리고_남은_질문을_이어서_묻는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    model_for = _turn_model_for(_departure_call("서울숲"), _proposal_call("어린이대공원"))
    searched, _ = _session(tmp_path, model_for, lambda question, later: None)
    searched.handle("/run recommend")
    asked = []

    def ask(question, later):
        asked.append(question.place_name)
        if question.kind == ApprovalKind.DEPARTURE:
            # 카드를 보는 사이 출발 시각이 지나 버린 뒤에 등록을 누른다
            session.now = datetime(2026, 12, 12, 9, 20, tzinfo=KST)
            return Answer.REGISTER
        return None

    session, shown = _session(tmp_path, model_for, ask)

    kept = session.handle("/questions")

    assert kept is True
    assert "이미 지난 시각입니다." in shown
    assert asked == ["서울숲", "어린이대공원"]


def test_열린_질문이_없을_때_questions는_기다리는_질문이_없다고_알린다(tmp_path):
    session, shown = _session(tmp_path)

    kept = session.handle("/questions")

    assert kept is True
    assert shown == ["답을 기다리는 질문이 없습니다."]


def _scheduled_departure(tmp_path):
    _deps(tmp_path).store.save_reminder(
        Reminder("서울숲", datetime(2026, 12, 19, 10, 20, tzinfo=KST)))


@pytest.mark.parametrize(("now_text", "lines"), [
    ("2026-12-19 10:19", ["보낼 알림이 없습니다."]),
    ("2026-12-19 10:20", ["[출발 알림]", "오늘은 서울숲에 가는 날이에요. 10:20에 출발하세요.",
                          "지금 사람이 얼마나 있는지는 확인하지 못했어요."]),
], ids=["출발 시각 전이면 보낼 알림이 없다", "출발 시각이 되면 알림을 보여 준다"])
def test_tick은_now로_옮긴_시각으로_보낼_출발_알림을_판단한다(tmp_path, now_text, lines):
    _scheduled_departure(tmp_path)
    session, shown = _session(tmp_path)
    session.handle(f"/now {now_text}")
    before = len(shown)

    kept = session.handle("/tick")

    assert kept is True
    assert shown[before:] == lines


def test_출발_알림은_그_장소의_지금_사람_수를_문장으로_알린다(tmp_path):
    _deps(tmp_path).store.save_reminder(Reminder("광화문·덕수궁", datetime(2026, 12, 10, 9, 40, tzinfo=KST)))
    session, shown = _session(tmp_path)
    session.handle("/now 2026-12-10 09:40")
    before = len(shown)

    session.handle("/tick")

    assert shown[before:] == ["[출발 알림]", "오늘은 광화문·덕수궁에 가는 날이에요. 09:40에 출발하세요.",
                              "지금 광화문·덕수궁은 사람이 적당해요."]


@pytest.mark.parametrize(("place", "level", "line"), [
    ("서울숲", "여유", "지금 서울숲은 한산해요."),
    ("서울숲", "보통", "지금 서울숲은 사람이 적당해요."),
    ("서울숲", "약간 붐빔", "지금 서울숲은 사람이 조금 많아요."),
    ("서울숲", "붐빔", "지금 서울숲은 사람이 많아요."),
    ("코엑스", "보통", "지금 코엑스는 사람이 적당해요."),
], ids=["여유", "보통", "약간 붐빔", "붐빔", "받침 없는 이름"])
def test_출발_알림의_사람_수_문장은_혼잡도_단계마다_다르다(place, level, line):
    crowd = CrowdResult(place, CrowdStatus.CURRENT_BEFORE_FORECAST, place, level)

    lines = departure_alert_lines(Reminder(place, datetime(2026, 12, 19, 9, 30, tzinfo=KST)), crowd)

    assert lines[-1] == line


def _scheduled_alert(tmp_path):
    _deps(tmp_path).store.save_alert(Alert(text="체육복", due_date=date(2026, 12, 22),
                                           notify_at=datetime(2026, 12, 21, 20, 0, tzinfo=KST),
                                           weekly=False, approval_id=1))


@pytest.mark.parametrize(("now_text", "lines"), [
    ("2026-12-21 19:59", ["보낼 알림이 없습니다."]),
    ("2026-12-21 20:00", ["[일정 알림]", "내일(12/22 화) 체육복 잊지 마세요."]),
], ids=["알림 시각 전이면 보낼 알림이 없다", "알림 시각이 되면 일정 알림 줄을 보여 준다"])
def test_chat의_tick은_시각이_된_일정_알림을_보이고_보낼_알림이_하나도_없으면_없다고_알린다(tmp_path, now_text, lines):
    # arrange
    _scheduled_alert(tmp_path)
    session, shown = _session(tmp_path)
    session.handle(f"/now {now_text}")
    before = len(shown)

    # act
    kept = session.handle("/tick")

    # assert
    assert kept is True
    assert shown[before:] == lines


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
    assert shown[0] == "┌─ 예시 데이터(재생 모드) · 관련도순 1건"
    assert shown[3].startswith("│ 1. ")
    assert shown[blank + 1] == "서울숲 후기를 찾아봤어요."


def test_블로그를_검색하지_않은_대화는_판단_메시지를_첫_줄로_보여_준다(tmp_path):
    session, shown = _session(tmp_path, lambda thread_id, step: FakeChatModel(responses=[_reply("좋아요.")]))

    session.handle("이번 주말 어디 갈까?")

    assert shown[0] == "좋아요."
    assert "" not in shown


def _welcome_text(profile, settings, open_count=0):
    return [text for _, text in welcome_lines(profile, settings, NOW, open_count)]


def test_시작_화면은_랑이_그림과_이름과_가족_프로필과_실행_상태를_보여_준다():
    settings = Settings(AIRANG_MODE="real", naver_client_id="id", naver_client_secret="secret")

    lines = _welcome_text(PROFILE, settings, open_count=2)

    screen = "\n".join(lines)
    assert "(^.^)" in screen
    assert "아이랑" in screen
    assert "아이 5세 6개월 · 성남시 분당구 · 차 있음" in screen
    assert "모드" not in screen
    assert "네이버 키" not in screen
    assert "지금 2026-12-09(수) 20:05 · 열린 질문 2개" in screen
    assert any("/help" in it for it in lines)


def test_시작_화면은_재생_모드일_때만_재생_모드_줄을_보이고_네이버_키_여부는_보이지_않는다():
    lines = _welcome_text(PROFILE, Settings(AIRANG_MODE="replay"))

    screen = "\n".join(lines)
    assert "재생 모드(녹화된 응답)" in screen
    assert "네이버 키" not in screen


def test_프로필이_없으면_시작_화면이_프로필_저장_명령을_안내한다():
    lines = _welcome_text(None, Settings(AIRANG_MODE="replay"))

    screen = "\n".join(lines)
    assert "프로필 없음" in screen
    assert "airang.cli profile" in screen


def test_시작_화면의_상태_상자는_한글이_섞여도_모든_줄의_화면_너비가_같다():
    lines = _welcome_text(PROFILE, Settings(AIRANG_MODE="real"))

    box = [it for it in lines if it and it[0] in "╭│╰"]
    assert len(box) >= 4
    assert len({get_cwidth(it) for it in box}) == 1


def _scripted(texts, car):
    queue = list(texts)
    asked = []

    def text(prompt):
        asked.append(prompt)
        return queue.pop(0)

    return text, lambda prompt: car, asked


def test_프로필_입력은_아이_생년월과_이름과_사는_곳과_차_여부를_물어_가족_프로필을_만든다():
    text, yes_no, asked = _scripted(["2022-03, 2024-07", " 지우 ", "서준", "  성동구 "], car=True)
    shown = []

    profile = ask_profile(text, yes_no, shown.append)

    assert profile.children == (Child(2022, 3, "지우"), Child(2024, 7, "서준"))
    assert asked[1:3] == ["2022-03생 아이 이름: ", "2024-07생 아이 이름: "]
    assert profile.region == "성동구"
    assert profile.has_car is True


def test_프로필_입력은_형식이_틀린_생년월과_빈_이름과_빈_사는_곳을_다시_묻는다():
    text, yes_no, asked = _scripted(["2022-13", "2022-03, 2024/07", "", "2022-12", "", "지우", "", "성동구"],
                                    car=False)
    shown = []

    profile = ask_profile(text, yes_no, shown.append)

    assert profile.children == (Child(2022, 12, "지우"),)
    assert profile.has_car is False
    assert len(asked) == 8
    assert shown.count("생년월은 2022-03처럼 적어 주세요. 아이가 여럿이면 쉼표로 나눠 적어 주세요.") == 3
    assert shown.count("아이 이름을 적어 주세요. 예: 지우") == 1
    assert shown.count("사는 곳을 적어 주세요. 예: 성동구") == 1


def test_대화_화면에는_실행_기록_파일_경로를_보이지_않는다(tmp_path):
    session, shown = _session(tmp_path, lambda thread_id, step: FakeChatModel(responses=[_reply("답이에요.")]))

    session.handle("이번 주말 어디 갈까?")

    assert shown == ["답이에요."]


def test_질문_카드는_번호_없이_종류_제목_아래에_장소와_문장_줄을_테두리로_묶는다():
    question = Question(4, ApprovalKind.DEPARTURE, "서울숲", "서울숲 어때요?\n출발 12/12(토) 09:20 → 도착 10:00")

    card = question_card(question)

    assert card.split("\n") == [
        "╭─ 출발 알림",
        "│ 서울숲",
        "│ 서울숲 어때요?",
        "│ 출발 12/12(토) 09:20 → 도착 10:00",
        "╰─",
    ]


@pytest.mark.parametrize(("source", "title"), [
    ("비서", "╭─ 후보 추가 · 비서 제안"),
    ("부모", "╭─ 후보 추가 · 부모 요청"),
])
def test_후보_추가_질문_카드_제목은_비서가_고른_곳인지_부모가_말한_곳인지_보인다(source, title):
    question = Question(1, ApprovalKind.CANDIDATE_ADD, "서울숲", "서울숲을 후보에 넣을까요?", source)

    card = question_card(question)

    assert card.split("\n")[0] == title


def test_질문_카드는_긴_문장을_단어_단위로_나눠_한_줄의_화면_너비를_넘기지_않는다():
    long = "성동구에서 가까운 서울숲을 추천합니다! 아이들이 뛰어놀기 좋은 넓은 잔디밭과 곤충식물원이 있어요."
    question = Question(1, ApprovalKind.CANDIDATE_ADD, "서울숲", long)

    body = question_card(question).split("\n")[2:-1]

    assert all(get_cwidth(it) <= 44 for it in body)
    assert " ".join(it.removeprefix("│ ") for it in body) == long


class FailingChatModel(FakeChatModel):
    error: Exception

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise self.error


@pytest.mark.parametrize("error, line", [
    (ModelRateLimitError("429 RESOURCE_EXHAUSTED\nquota details"),
     "오늘 모델 사용 한도를 다 썼습니다. 한도가 풀린 뒤 다시 말해 주세요."),
    (ModelError("500 INTERNAL\nserver details"), "비서를 부르지 못했습니다: 500 INTERNAL"),
    (ModelError("Error calling model 'x' (NOT_FOUND): 404 NOT_FOUND. {'error': {'code': 404}}"),
     "비서를 부르지 못했습니다: Error calling model 'x' (NOT_FOUND): 404 NOT_FOUND."),
], ids=["사용 한도 초과", "그 밖의 모델 오류", "오류 본문이 붙은 모델 오류"])
def test_모델_호출이_실패해도_대화는_끝나지_않고_한_줄로_알린다(tmp_path, error, line):
    session, shown = _session(tmp_path, lambda thread_id, step: FailingChatModel(responses=[], error=error))

    keep_going = session.handle("이번 주말 어디 갈까?")

    assert keep_going is True
    assert shown == [line]


def test_모델_밖의_오류도_대화를_끝내지_않고_한_줄로_알리며_자세한_내용은_로그로_남긴다(tmp_path, caplog):
    error = RuntimeError("Gemini 응답을 읽지 못함\n긴 오류 내용")
    session, shown = _session(tmp_path, lambda thread_id, step: FailingChatModel(responses=[], error=error))

    keep_going = session.handle("이번 주말 어디 갈까?")

    assert keep_going is True
    assert shown == ["처리하지 못했습니다: Gemini 응답을 읽지 못함"]
    assert "긴 오류 내용" in caplog.text


class RecordingChatModel(FakeChatModel):
    received: list = []

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(list(messages))
        return super()._generate(messages, stop, run_manager, **kwargs)


@pytest.mark.parametrize("lines", [
    ["내일 체육복", "금요일 낮잠 이불"],
    ["내일 체육복\n금요일 낮잠 이불"],
], ids=["줄을 하나씩 넣은 경우", "여러 줄이 한 번에 들어온 경우"])
def test_알림장_명령_뒤_빈_줄까지_들어온_줄은_알림장_표시와_함께_한_메시지로_비서에게_간다(tmp_path, lines):
    # arrange
    models = []

    def model_for(thread_id, step):
        models.append(RecordingChatModel(responses=[_reply("알림장을 읽었어요.")]))
        return models[-1]

    session, shown = _session(tmp_path, model_for)

    # act
    session.handle("/알림장")
    for it in lines:
        session.handle(it)
    session.handle("")

    # assert
    assert shown[0] == "알림장을 붙여 넣고 빈 줄에서 Enter를 누르세요."
    assert len(models) == 1
    assert str(models[0].received[0][-1].content).endswith("알림장:\n내일 체육복\n금요일 낮잠 이불")


def test_알림장에_아무것도_넣지_않고_빈_줄을_누르면_비서를_부르지_않고_비어_있다고_알린다(tmp_path):
    # arrange
    steps = []

    def model_for(thread_id, step):
        steps.append(step)
        return FakeChatModel(responses=[_reply("좋아요.")])

    session, shown = _session(tmp_path, model_for)

    # act
    session.handle("/알림장")
    session.handle("")
    session.handle("이번 주말 어디 갈까?")

    # assert
    assert shown == ["알림장을 붙여 넣고 빈 줄에서 Enter를 누르세요.", "알림장이 비어 있습니다.", "좋아요."]
    assert steps == ["turn-1"]


def test_알림장을_모으는_중에도_quit은_대화를_끝낸다(tmp_path):
    # arrange
    session, _ = _session(tmp_path)
    session.handle("/알림장")
    session.handle("내일 체육복")

    # act
    kept = session.handle("/quit")

    # assert
    assert kept is False


def _notice_alerts():
    def alert(call_id, text, due_date, weekly):
        args = {"text": text, "due_date": due_date, "weekly": weekly, "message": f"{text} 알림을 등록할까요?"}
        return {"name": "schedule_alert", "args": args, "id": call_id}

    return AIMessage(content="", tool_calls=[
        alert("call_alert_1", "체육복", "2026-12-22", False),
        alert("call_alert_2", "낮잠 이불", "2026-12-18", True)])


def test_알림장에_날짜가_있는_항목이_둘이면_일정_알림_질문_두_개를_묻고_다_답하면_준비물_목록_답변이_보인다(tmp_path):
    # arrange
    steps = []
    listed = "알림장 준비물이에요.\n- 체육복\n- 낮잠 이불\n- 개인 컵"

    def model_for(thread_id, step):
        steps.append(step)
        if step == "turn-1":
            return FakeChatModel(responses=[_notice_alerts()])
        if step.startswith("answer-"):
            return FakeChatModel(responses=[_reply(listed)])
        raise AssertionError(f"부르면 안 되는 단계: {step}")

    answers = {"체육복": Answer.REGISTER, "낮잠 이불": Answer.PASS}
    asked = []

    def ask(question, later):
        asked.append(question)
        return answers[question.place_name]

    session, shown = _session(tmp_path, model_for, ask)

    # act
    for it in ["/알림장", "내일 체육복", "금요일 낮잠 이불 (매주)", "매일 개인 컵", ""]:
        session.handle(it)

    # assert
    assert [it for it in steps if it.startswith("turn-")] == ["turn-1"]
    assert sorted((it.kind, it.place_name) for it in asked) == [
        (ApprovalKind.SCHEDULE_ALERT, "낮잠 이불"),
        (ApprovalKind.SCHEDULE_ALERT, "체육복")]
    assert shown[-1] == listed
    assert [it.text for it in _deps(tmp_path).store.list_scheduled_alerts()] == ["체육복"]


def test_help는_알림장_명령을_안내한다():
    # assert
    assert "/알림장" in HELP


def test_시계를_넘기면_지금이_흐르고_now로_옮긴_시각부터_다시_흐른다(tmp_path):
    real = [datetime(2026, 12, 15, 18, 0, tzinfo=KST)]
    session = ChatSession(_assistant(tmp_path), THREAD_ID, real[0], [].append, None, None, clock=lambda: real[0])

    real[0] += timedelta(minutes=5)
    flowed = session.now
    session.handle("/now 2026-12-19 07:59")
    real[0] += timedelta(minutes=1)

    assert (flowed, session.now) == (datetime(2026, 12, 15, 18, 5, tzinfo=KST),
                                     datetime(2026, 12, 19, 8, 0, tzinfo=KST))


@pytest.mark.parametrize(("now_text", "lines"), [
    ("2026-12-21 19:59", []),
    ("2026-12-21 20:00", ["[일정 알림]", "내일(12/22 화) 체육복 잊지 마세요."]),
], ids=["할 일이 없으면 아무것도 출력하지 않는다", "때가 된 일정 알림 줄을 보여 준다"])
def test_자동_확인은_때가_된_알림만_보여_주고_할_일이_없으면_아무것도_출력하지_않는다(tmp_path, now_text, lines):
    _scheduled_alert(tmp_path)
    session, shown = _session(tmp_path)
    session.handle(f"/now {now_text}")
    before = len(shown)

    session.check_due()

    assert shown[before:] == lines


def test_자동_확인은_돌_차례인_추천을_한_번만_돌려_나중에를_더한_카드로_묻는다(tmp_path):
    _deps(tmp_path).store.save_profile(PROFILE)
    ask, asked = _asking(Answer.REGISTER)
    session, shown = _session(tmp_path, _turn_model_for(_departure_call("서울숲")), ask)
    session.handle("/now 2026-12-12 08:00")

    session.check_due()
    session.check_due()

    assert [(question.place_name, later) for question, later in asked] == [("서울숲", True)]
    assert [it.place_key for it in _deps(tmp_path).store.list_scheduled_reminders()] == ["서울숲"]


@pytest.mark.parametrize(("due_date", "weekly", "lines"), [
    (date(2026, 12, 22), False, ["[일정 알림]", "내일(12/22 화) 체육복 잊지 마세요."]),
    (date(2026, 12, 21), False, ["[일정 알림]", "오늘(12/21 월) 체육복 잊지 마세요."]),
    (date(2026, 12, 24), False, ["[일정 알림]", "12/24(목) 체육복 잊지 마세요."]),
    (date(2026, 12, 22), True, ["[일정 알림]", "내일(12/22 화) 체육복 잊지 마세요.", "매주 화요일 일정이라 매주 알려 드려요."]),
], ids=["다음 날 보내는 것", "당일 보내는 것", "며칠 뒤 보내는 것", "매주 보내는 것"])
def test_일정_알림은_보내는_날을_알림_날짜에서_가까운_말로_알리고_매주면_요일을_덧붙인다(due_date, weekly, lines):
    alert = Alert(text="체육복", due_date=due_date, notify_at=datetime(2026, 12, 21, 20, 0, tzinfo=KST),
                  weekly=weekly, approval_id=1)

    assert schedule_alert_lines(alert) == lines


def test_시작_화면은_아이_이름이_있으면_아이_대신_이름으로_나이를_보여_준다():
    profile = FamilyProfile(chat_id=0, children=(Child(2021, 6, "지우"), Child(2024, 3, "서준")),
                            region="성남시 분당구", has_car=True)

    screen = "\n".join(_welcome_text(profile, Settings(AIRANG_MODE="real")))

    assert "지우 5세 6개월, 서준 2세 9개월 · 성남시 분당구 · 차 있음" in screen
