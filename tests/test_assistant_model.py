import json
from unittest.mock import MagicMock

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langsmith import Client, tracing_context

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


def _incomplete():
    return AIMessage(content="", response_metadata={"status": "incomplete",
                                                    "incomplete_details": {"reason": "max_messages"}})


@pytest.mark.parametrize(("responses", "expected_status", "calls"), [
    pytest.param([_incomplete(), AIMessage(content="완료")], None, 2, id="두 번째 응답이 끝까지 오면 그 응답"),
    pytest.param([_incomplete(), _incomplete()], "incomplete", 2, id="두 번 모두 끊기면 더 부르지 않고 두 번째 응답"),
    pytest.param([AIMessage(content="완료")], None, 1, id="끝까지 온 응답은 다시 부르지 않음"),
])
def test_실제_모드에서_응답이_중간에_끊기면_한_번만_다시_불러_그_응답을_저장한다(tmp_path, responses, expected_status, calls):
    inner = FakeChatModel(responses=responses)
    model = RecordedChatModel(mode="real", folder=tmp_path, inner=inner)

    result = model.invoke([HumanMessage(content="지금 추천해 줘")])

    assert inner.calls == calls
    assert result.response_metadata.get("status") == expected_status
    saved = json.loads((tmp_path / "001.json").read_text(encoding="utf-8"))
    assert saved["message"]["data"]["response_metadata"].get("status") == expected_status


def test_실제_모드는_LangSmith에_모델_호출을_한_번만_남긴다(tmp_path):
    client = MagicMock(spec=Client)
    inner = FakeChatModel(responses=[AIMessage(content="안녕하세요")])
    model = RecordedChatModel(mode="real", folder=tmp_path, inner=inner)

    with tracing_context(enabled=True, client=client, project_name="test"):
        model.invoke([HumanMessage(content="안녕")])

    names = [it.kwargs["name"] for it in client.create_run.call_args_list]
    assert names == ["RecordedChatModel"]
