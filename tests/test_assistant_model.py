import json

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool

from airang.assistant.model import RecordedChatModel, ReplayMismatchError
from airang.tools.recorder import ReplayMissingError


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
        self.bound_tool_names = [it.name for it in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        message = self.responses[self.calls]
        self.calls += 1
        return ChatResult(generations=[ChatGeneration(message=message)])


@tool
def check_crowd(place_name: str, arrival: str) -> str:
    """장소의 혼잡도를 확인한다."""
    return "약간 붐빔"


FIRST_INPUT = [HumanMessage(content="이번 주말 어디 갈까?", id="human-1")]
SECOND_INPUT = [
    HumanMessage(content="이번 주말 어디 갈까?", id="human-1"),
    AIMessage(content="", id="ai-1", tool_calls=[
        {"name": "check_crowd", "args": {"place_name": "서울숲", "arrival": "2026-12-12 11:00"}, "id": "call_1"}]),
]


def fake_responses():
    return [
        AIMessage(content="", tool_calls=[
            {"name": "check_crowd", "args": {"place_name": "서울숲", "arrival": "2026-12-12 11:00"}, "id": "call_1"}]),
        AIMessage(content="서울숲은 11시에 약간 붐벼요."),
    ]


def record_two_calls(folder):
    model = RecordedChatModel(mode="real", folder=folder, inner=FakeChatModel(responses=fake_responses()))
    model.invoke(FIRST_INPUT)
    model.invoke(SECOND_INPUT)


def test_실제_모드는_모델_응답과_입력_요약값을_호출_순번_파일로_저장한다(tmp_path):
    model = RecordedChatModel(mode="real", folder=tmp_path, inner=FakeChatModel(responses=fake_responses()))

    model.invoke(FIRST_INPUT)
    model.invoke(SECOND_INPUT)

    assert sorted(it.name for it in tmp_path.iterdir()) == ["001.json", "002.json"]
    first = json.loads((tmp_path / "001.json").read_text(encoding="utf-8"))
    second = json.loads((tmp_path / "002.json").read_text(encoding="utf-8"))
    assert first["input_digest"] and second["input_digest"]
    assert first["input_digest"] != second["input_digest"]
    assert first["message"]["data"]["tool_calls"][0]["name"] == "check_crowd"
    assert second["message"]["data"]["content"] == "서울숲은 11시에 약간 붐벼요."


def test_실제_모드는_받은_도구를_감싼_모델에_묶어_넘긴다(tmp_path):
    inner = FakeChatModel(responses=fake_responses())
    model = RecordedChatModel(mode="real", folder=tmp_path, inner=inner)

    model.bind_tools([check_crowd]).invoke(FIRST_INPUT)

    assert inner.bound_tool_names == ["check_crowd"]


def test_재생_모드는_감싼_모델_없이_저장한_응답을_순서대로_돌려준다(tmp_path):
    record_two_calls(tmp_path)
    model = RecordedChatModel(mode="replay", folder=tmp_path, inner=None)

    first = model.invoke(FIRST_INPUT)
    second = model.invoke(SECOND_INPUT)

    expected = fake_responses()
    assert first.tool_calls == expected[0].tool_calls
    assert second.content == expected[1].content
    assert second.tool_calls == []


def test_재생_입력의_메시지_내용이_저장할_때와_다르면_멈춘다(tmp_path):
    record_two_calls(tmp_path)
    model = RecordedChatModel(mode="replay", folder=tmp_path, inner=None)

    with pytest.raises(ReplayMismatchError):
        model.invoke([HumanMessage(content="이번 주말 동물원 갈까?", id="human-1")])


def test_재생_입력이_메시지_id만_다르면_같은_응답을_돌려준다(tmp_path):
    record_two_calls(tmp_path)
    model = RecordedChatModel(mode="replay", folder=tmp_path, inner=None)

    result = model.invoke([HumanMessage(content="이번 주말 어디 갈까?", id="other-id")])

    assert result.tool_calls == fake_responses()[0].tool_calls


def test_재생할_저장_응답이_없으면_멈춘다(tmp_path):
    record_two_calls(tmp_path)
    model = RecordedChatModel(mode="replay", folder=tmp_path, inner=None)
    model.invoke(FIRST_INPUT)
    model.invoke(SECOND_INPUT)

    with pytest.raises(ReplayMissingError):
        model.invoke(SECOND_INPUT)
