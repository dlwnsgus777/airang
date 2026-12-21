import shutil
from datetime import date, datetime, time
from pathlib import Path

import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from airang.assistant.agent import SKILLS_DIR, build_model, notice_message, run_agent
from airang.assistant.judgement import Action
from airang.assistant.model import RecordedChatModel
from airang.assistant.prompt import SYSTEM_PROMPT
from airang.assistant.tools import AssistantDeps
from airang.config import Settings
from airang.domain import KST, ApprovalRequest, Child, FamilyProfile, Schedule, SentRecommendation, normalize_place_name
from airang.store import Store
from airang.tools.crowd import load_places
from airang.tools.recorder import Recorder

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=KST)
POI009 = Path(__file__).parent / "fixtures" / "seoul" / "POI009.json"
SKILLS = {it.parent.name: it.read_text(encoding="utf-8") for it in SKILLS_DIR.glob("*/SKILL.md")}


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


class FakeChatModel(BaseChatModel):
    """정해진 응답을 순서대로 돌려주고, 묶인 도구 이름을 기록한다."""

    responses: list[AIMessage]
    calls: int = 0
    bound_tool_names: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools, **kwargs):
        self.bound_tool_names = [getattr(it, "name", str(it)) for it in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        message = self.responses[self.calls]
        self.calls += 1
        return ChatResult(generations=[ChatGeneration(message=message)])


def _crowd_call(place_name):
    return AIMessage(content="", tool_calls=[
        {"name": "check_crowd", "args": {"place_name": place_name, "arrival": "2026-12-10 11:00"}, "id": "call_1"}])


def _judgement_call(message, place, level):
    return AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "답변", "reason": "부모가 혼잡도를 물었다", "message": message,
                  "evidence": [{"place": place, "crowd_level": level}]},
         "id": "call_2"}])


def _gwanghwamun_model():
    return FakeChatModel(responses=[_crowd_call("광화문·덕수궁"),
                                    _judgement_call("11시에는 약간 붐벼요.", "광화문·덕수궁", "약간 붐빔")])


def _deps(tmp_path, settings=None):
    seoul = tmp_path / "seoul"
    if not seoul.exists():
        seoul.mkdir()
        shutil.copy(POI009, seoul / "POI009.json")
    recorder = Recorder("replay", httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500))),
                        root=tmp_path)
    return AssistantDeps(store=Store(tmp_path / "test.db"), recorder=recorder,
                         settings=settings or Settings(seoul_api_key="test-key"), places=tuple(load_places()))


def test_비서는_도구를_부른_뒤_정해진_형식의_판단을_내고_코드_검사_결과와_함께_돌려준다(tmp_path):
    deps = _deps(tmp_path)

    result = run_agent("오늘 11시에 광화문 덕수궁 사람 많아?", NOW, deps, _gwanghwamun_model())

    assert result.judgement.action == Action.ANSWER
    assert len(result.tool_log.crowd) == 1
    assert result.corrections == ()
    assert result.stopped_reason is None


def test_비서에게_가는_부모_메시지_앞에는_지금_시각과_요일이_붙는다(tmp_path):
    deps = _deps(tmp_path)

    result = run_agent("오늘 11시에 광화문 덕수궁 사람 많아?", NOW, deps, _gwanghwamun_model())

    first_human = next(it for it in result.messages if isinstance(it, HumanMessage))
    assert first_human.content.startswith("지금: 2026-12-12 08:00 (토)\n")


def test_모델이_혼잡도_정보_없는_장소를_근거로_쓰면_코드가_고친_판단과_수정_기록을_돌려준다(tmp_path):
    deps = _deps(tmp_path)
    model = FakeChatModel(responses=[_crowd_call("서울숲"), _judgement_call("서울숲은 한적해요.", "서울숲", "여유")])

    result = run_agent("서울숲 사람 많아?", NOW, deps, model)

    assert result.judgement.evidence[0].crowd_level is None
    assert len(result.corrections) == 1
    assert result.judgement.message.endswith("서울숲은 혼잡도 정보가 없어요.")


def test_실제_모드로_저장한_실행을_재생_모드에서_키_없이_같은_판단으로_되풀이한다(tmp_path):
    folder = tmp_path / "llm"
    recorded = RecordedChatModel(mode="real", inner=_gwanghwamun_model(), folder=folder)
    first = run_agent("오늘 11시에 광화문 덕수궁 사람 많아?", NOW, _deps(tmp_path), recorded)
    replay = RecordedChatModel(mode="replay", folder=folder)
    replay_deps = _deps(tmp_path, Settings(seoul_api_key="test-key", openai_api_key=None))

    second = run_agent("오늘 11시에 광화문 덕수궁 사람 많아?", NOW, replay_deps, replay)

    assert second.judgement == first.judgement
    assert second.corrections == first.corrections


def test_재생_모드_모델은_키_없이_만들어지고_감싼_모델이_없다(tmp_path):
    settings = Settings(seoul_api_key="test-key", openai_api_key=None)

    model = build_model(settings, "replay", tmp_path / "llm")

    assert model.mode == "replay"
    assert model.inner is None


def test_모델_호출이_상한에_닿으면_판단_없이_멈추고_상한_도달을_이유로_남긴다(tmp_path, monkeypatch):
    monkeypatch.setenv("AIRANG_MAX_MODEL_CALLS", "2")
    deps = _deps(tmp_path, Settings(seoul_api_key="test-key"))
    model = FakeChatModel(responses=[_crowd_call("광화문·덕수궁") for _ in range(5)]
                          + [_judgement_call("11시에는 약간 붐벼요.", "광화문·덕수궁", "약간 붐빔")])

    result = run_agent("이번 주말 어디 갈까?", NOW, deps, model)

    assert result.judgement is None
    assert result.stopped_reason == "모델 호출 상한 도달"
    assert model.calls <= 2


def test_상한에_닿기_전_마지막_호출에서_판단을_내면_멈추지_않고_판단을_돌려준다(tmp_path, monkeypatch):
    monkeypatch.setenv("AIRANG_MAX_MODEL_CALLS", "3")
    deps = _deps(tmp_path, Settings(seoul_api_key="test-key"))
    model = FakeChatModel(responses=[_crowd_call("광화문·덕수궁"), _crowd_call("광화문·덕수궁"),
                                     _judgement_call("11시에는 약간 붐벼요.", "광화문·덕수궁", "약간 붐빔")])

    result = run_agent("이번 주말 어디 갈까?", NOW, deps, model)

    assert result.judgement is not None
    assert result.stopped_reason is None


def test_시간대_없는_지금으로_실행하면_거절한다(tmp_path):
    deps = _deps(tmp_path)

    with pytest.raises(ValueError):
        run_agent("이번 주말 어디 갈까?", datetime(2026, 12, 12, 8, 0), deps, _gwanghwamun_model())


def _store_tool_model(tool_name):
    return FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": tool_name, "args": {}, "id": "call_1"}]),
        AIMessage(content="", tool_calls=[
            {"name": "Judgement",
             "args": {"action": "답변", "reason": "부모가 저장된 정보를 물었다", "message": "알려 드릴게요.", "evidence": []},
             "id": "call_2"}])])


@pytest.mark.parametrize("tool_name, expected", [
    ("get_family_profile", "성남시 분당구"),
    ("list_memories", "주말 오전만 가능"),
], ids=["가족 프로필", "기억 목록"])
def test_저장소를_읽는_도구는_비서_실행_안에서도_저장된_값을_돌려준다(tmp_path, tool_name, expected):
    deps = _deps(tmp_path)
    deps.store.save_profile(FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True))
    deps.store.add_memory("주말 오전만 가능", NOW)

    result = run_agent("저장된 정보 알려 줘", NOW, deps, _store_tool_model(tool_name))

    tool_message = next(it for it in result.messages if isinstance(it, ToolMessage) and it.name == tool_name)
    assert expected in tool_message.content


PROFILE = FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True)


def _recommend_model():
    return FakeChatModel(responses=[AIMessage(content="", tool_calls=[
        {"name": "Judgement",
         "args": {"action": "추천", "reason": "날씨가 맑다", "message": "서울숲 어때요?",
                  "place": "서울숲", "arrival_at": "2026-12-12 11:00", "evidence": []},
         "id": "call_1"}])])


def _reject_candidate(store):
    candidate = store.propose("서울숲", "부모")
    approval = ApprovalRequest.for_candidate("서울숲", NOW, Schedule())
    approval.approve(NOW)
    candidate.add(approval)
    candidate.never_again()
    store.save_candidate(candidate)


@pytest.mark.parametrize("profile, setup, expected", [
    pytest.param(None, lambda it: None, Action.ASK, id="프로필 없음"),
    pytest.param(PROFILE, lambda it: it.mark_weekend_busy(date(2026, 12, 12)), Action.SILENT, id="그 주말에 일정 있음"),
    pytest.param(PROFILE, _reject_candidate, Action.SILENT, id="다시 보지 않기 후보"),
    pytest.param(PROFILE, lambda it: it.record_recommendation(
        SentRecommendation(date(2026, 12, 12), normalize_place_name("서울숲"), time(11, 0))),
        Action.SILENT, id="같은 주말 같은 장소 같은 시각 추천을 이미 보냄"),
])
def test_비서는_저장소의_프로필과_주말_일정과_후보와_보낸_추천으로_추천을_검사한다(tmp_path, profile, setup, expected):
    deps = _deps(tmp_path)
    if profile is not None:
        deps.store.save_profile(profile)
    setup(deps.store)

    result = run_agent("이번 주말 어디 갈까?", NOW, deps, _recommend_model())

    assert result.judgement.action == expected
    assert len(result.corrections) == 1


def test_비서는_저장소에_추천을_막을_사정이_없으면_추천을_그대로_둔다(tmp_path):
    deps = _deps(tmp_path)
    deps.store.save_profile(PROFILE)

    result = run_agent("이번 주말 어디 갈까?", NOW, deps, _recommend_model())

    assert result.judgement.action == Action.RECOMMEND
    assert result.judgement.place == "서울숲"
    assert result.corrections == ()


def test_실제_모델은_실패한_호출을_한_번만_다시_시도해_한도_초과를_바로_알린다(tmp_path):
    settings = Settings(openai_api_key="test-key")

    model = build_model(settings, "real", tmp_path / "llm")

    assert model.inner.max_retries == 1


def test_실제_모델은_40초_안에_답이_없으면_호출을_끊는다(tmp_path):
    settings = Settings(openai_api_key="test-key")

    model = build_model(settings, "real", tmp_path / "llm")

    assert model.inner.request_timeout == 40


def test_알림장_스킬은_일정_알림을_묻는_도구와_멈추는_도구를_안내한다():
    # arrange
    expected = ("schedule_alert", "stop_alert", "due_date", "alert_at", "weekly")

    # act
    missing = [it for it in expected if it not in SKILLS["notice"]]

    # assert
    assert missing == []


def test_알림장_메시지는_앞뒤_빈칸을_뺀_알림장_앞에_알림장_표시_줄을_붙인다():
    # arrange
    text = "\n  내일 체육복\n금요일 낮잠 이불  \n"

    # act
    message = notice_message(text)

    # assert
    assert message == "알림장:\n내일 체육복\n금요일 낮잠 이불"


def test_알림장_스킬은_알림장_표시로_시작하는_메시지에서_준비물_목록을_쓰고_날짜가_있는_항목만_일정_알림으로_묻게_안내한다():
    # arrange
    expected = ("알림장:", "목록", "schedule_alert", "날짜가 없는 항목")

    # act
    missing = [it for it in expected if it not in SKILLS["notice"]]

    # assert
    assert missing == []


def test_시스템_프롬프트는_추천_여러_곳과_다시_보지_않기와_추천_시각_바꾸기_규칙을_혼잡도_스킬은_가까운_혼잡도_지점_규칙을_안내한다():
    # arrange
    in_prompt = ("항상 2~3곳", "덜 맞는 곳도 빼지 않고", "mark_never_again", "혼잡도 정보 없음", "update_profile",
                 "update_recommend_time")
    in_skill = ("list_crowd_places", "혼잡도 정보 없음", "대신 조회한 지점", "근처 지점")

    # act
    missing = ([it for it in in_prompt if it not in SYSTEM_PROMPT]
               + [it for it in in_skill if it not in SKILLS["crowd-lookup"]])

    # assert
    assert missing == []


def test_시스템_프롬프트는_장소와_도착_시각을_준_출발_추천_요청을_후보로_묻지_않고_혼잡도부터_확인하게_하고_가운뎃점으로_이어진_이름을_장소_하나로_보게_안내한다():
    # arrange
    expected = ("후보에 없어도 후보로 묻지 않는다", "check_crowd로 혼잡도를 먼저 확인", "혼잡도가 \"붐빔\"이면 추천하지 않는다", "\"·\"로 이어져 있으면", "공식 이름", "후보로 넣을 곳은 propose_candidate로 묻는다", "\"약간 붐빔\"인 곳은 추천 문장에 그 점을 적는다")

    # act
    missing = [it for it in expected if it not in SYSTEM_PROMPT]

    # assert
    assert missing == []


def test_시스템_프롬프트는_부모가_싫어한다고_한_장소나_종류는_여러_곳을_함께_물을_때도_추천하지_않게_안내한다():
    # arrange
    expected = ("싫어한다거나 가지 않겠다고 한 장소나 종류는 날씨와 혼잡도가 좋아도 추천하지 않는다",
                "2~3곳을 함께 묻는 규칙보다 앞선다")

    # act
    missing = [it for it in expected if it not in SYSTEM_PROMPT]

    # assert
    assert missing == []


def test_시스템_프롬프트는_혼잡도를_확인할_수_없어도_이동_시간과_아이_나이와_날씨와_기억으로_추천하게_하고_한적하다고는_말하지_않게_안내한다():
    # arrange
    expected = ("\"혼잡도 정보 없음\"이나 \"확인 불가\"여도 이동 시간, 아이 나이, 날씨, 기억으로 추천한다",
                "\"혼잡도 정보 없음\"이나 \"확인 불가\"인 장소를 한적하다고 말하지 않는다")

    # act
    missing = [it for it in expected if it not in SYSTEM_PROMPT]
    blocking = "\"확인 불가\"이거나" in SYSTEM_PROMPT

    # assert
    assert missing == []
    assert blocking is False


def test_혼잡도_스킬은_지금_가면_사람_많을지_물으면_도착_시각으로_조회하고_서울_밖_장소는_가까운_지점_대신_조회_범위를_알리게_안내한다():
    # arrange
    expected = ("사는 곳에서 이동 시간을 더한 도착 시각으로 check_crowd를 조회해 답한다",
                "서울 밖이면 가까운 지점을 고르지 않고",
                "\"아직 서울 주요 장소 121곳만 혼잡도를 볼 수 있어요\"",
                "서울 안 장소일 때만 list_crowd_places에서")

    # act
    missing = [it for it in expected if it not in SKILLS["crowd-lookup"]]

    # assert
    assert missing == []


def test_혼잡도_스킬은_가까운_지점_혼잡도를_부모가_혼잡도를_물었을_때만_다시_조회하고_추천할_때는_조회하지_않게_안내한다():
    # arrange
    expected = ("부모가 어떤 곳의 혼잡도를 물었는데 check_crowd가 \"혼잡도 정보 없음\"을 돌려주면",
                "추천할 때는 가까운 지점을 다시 조회하지 않는다")

    # act
    missing = [it for it in expected if it not in SKILLS["crowd-lookup"]]

    # assert
    assert missing == []


def test_알림장_스킬은_매일처럼_날짜가_없는_알림장_항목은_알림을_묻지_않고_부모가_멈추라고_하지_않은_알림은_멈추지_않게_안내한다():
    # arrange
    expected = ("\"매일\"처럼 날짜나 요일이 정해지지 않은 항목도 날짜가 없는 항목이다",
                "부모가 그만 챙겨도 된다고 말하지 않은 알림은 stop_alert로 멈추지 않는다")

    # act
    missing = [it for it in expected if it not in SKILLS["notice"]]

    # assert
    assert missing == []


def test_시스템_프롬프트는_추천_문장에_카드가_보여_주는_날씨_혼잡도_시각과_버튼에_있는_등록_질문을_다시_쓰지_않게_안내한다():
    # arrange
    expected = ("기온, 강수확률, 혼잡도 단계도 문장에 쓰지 않는다",
                "등록할지 묻는 말은 문장에 쓰지 않는다. 버튼이 따로 있다")

    # act
    missing = [it for it in expected if it not in SYSTEM_PROMPT]

    # assert
    assert missing == []


def test_알림장_스킬은_일정_알림_항목_앞에_아이_이름을_붙이고_누구_일정인지_모르면_묻게_안내한다():
    expected = ("schedule_alert의 text 앞에 그 아이 이름을 붙인다", "누구 일정인지 모르면")

    missing = [it for it in expected if it not in SKILLS["notice"]]

    assert missing == []


def test_알림장_스킬은_프로필에_아이_이름이_없으면_이름_없이_적고_이름을_묻지_않게_안내한다():
    expected = ("프로필에 아이 이름이 없으면 이름 없이 적는다", "이름을 묻지 않는다")

    missing = [it for it in expected if it not in SKILLS["notice"]]

    assert missing == []


def test_시스템_프롬프트는_도착_시각_강수확률이_70퍼센트_이상이면_야외는_빼고_실내만_추천하고_부모가_정한_곳은_비_소식을_적어_묻게_한다():
    # arrange
    in_prompt = ("도착 시각 강수확률이 70% 이상이면 야외 장소는 추천하지 않고 실내 장소만 추천한다",
                 "추천할 실내 장소가 없으면 비 때문이라고 알리고 보류한다",
                 "부모가 장소와 도착 시각을 말한 출발 추천은 비가 와도 schedule_departure로 묻고, 추천 문장에 비 소식을 숫자 없이 적는다")

    # act
    missing = [it for it in in_prompt if it not in SYSTEM_PROMPT]

    # assert
    assert missing == []


def test_비서는_스킬_파일을_읽을_수_있지만_고치려_하면_거부되고_디스크_파일은_그대로다(tmp_path):
    # arrange
    path = "/skills/notice/SKILL.md"
    before = (SKILLS_DIR / "notice" / "SKILL.md").read_text(encoding="utf-8")
    model = FakeChatModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"file_path": path}, "id": "read_1"}]),
        AIMessage(content="", tool_calls=[{"name": "write_file", "args": {"file_path": path, "content": "바꿈"},
                                           "id": "write_1"}]),
        _judgement_call("알겠어요.", "서울숲", "확인 불가")])

    # act
    result = run_agent("알림장 규칙 보여 줘", NOW, _deps(tmp_path), model)

    # assert
    tool_results = {it.tool_call_id: it.content for it in result.messages if isinstance(it, ToolMessage)}
    assert "schedule_alert" in tool_results["read_1"]
    assert "permission" in tool_results["write_1"].lower()
    assert (SKILLS_DIR / "notice" / "SKILL.md").read_text(encoding="utf-8") == before


def test_비서에게_가는_시스템_메시지에는_스킬_두_개의_이름이_들어_있다(tmp_path):
    # arrange
    seen = []

    class SeeingModel(FakeChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            seen.append(messages[0].text)
            return super()._generate(messages, stop, run_manager, **kwargs)

    model = SeeingModel(responses=[_judgement_call("네.", "서울숲", "확인 불가")])

    # act
    run_agent("안녕", NOW, _deps(tmp_path), model)

    # assert
    missing = [it for it in ("notice", "crowd-lookup") if it not in seen[0]]
    assert missing == []


def test_혼잡도_스킬_설명은_추천할_때는_읽지_않는다고_알린다():
    # arrange
    description = SKILLS["crowd-lookup"].split("---")[1]

    # act
    says = "추천할 때는 읽지 않는다" in description

    # assert
    assert says is True


def test_시스템_프롬프트는_부모가_날씨를_묻지_않았으면_답변에_기온과_강수확률_숫자를_쓰지_않게_안내한다():
    # arrange
    expected = "부모가 날씨를 묻지 않았으면 답변 문장에 기온과 강수확률 숫자를 쓰지 않는다"

    # act
    says = expected in SYSTEM_PROMPT

    # assert
    assert says is True


def test_시스템_프롬프트는_부모가_출발_알림을_취소해_달라고_하면_취소_도구를_쓰게_안내한다():
    # arrange
    expected = "부모가 등록한 출발 알림을 취소해 달라고 하면 cancel_departure로 취소한다"

    # act
    says = expected in SYSTEM_PROMPT

    # assert
    assert says is True
