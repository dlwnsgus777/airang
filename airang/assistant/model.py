import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, message_to_dict, messages_from_dict
from langchain_core.outputs import ChatGeneration, ChatResult
from langsmith import tracing_context

from airang.tools.recorder import ReplayMissingError


class ReplayMismatchError(RuntimeError):
    """재생할 때 모델 입력이 저장할 때와 다르면 난다."""


def message_digest(messages: list[BaseMessage]) -> str:
    rows = [{"type": it.type, "content": it.content,
             "tool_calls": [{"name": call["name"], "args": call["args"]}
                            for call in getattr(it, "tool_calls", [])]}
            for it in messages]
    text = json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class RecordedChatModel(BaseChatModel):
    mode: Literal["replay", "real"]
    folder: Path
    inner: BaseChatModel | None = None
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "recorded"

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):
        return self.bind(tools=tools, tool_choice=tool_choice, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        self.calls += 1
        path = self.folder / f"{self.calls:03d}.json"
        digest = message_digest(messages)
        if self.mode == "replay":
            if not path.exists():
                raise ReplayMissingError(f"저장된 모델 응답이 없습니다: {path.name}")
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["input_digest"] != digest:
                raise ReplayMismatchError(f"{path.name}의 입력이 저장할 때와 다릅니다.")
            message = messages_from_dict([saved["message"]])[0]
        else:
            model = self.inner
            tools = kwargs.pop("tools", None)
            if tools:
                options = {key: value for key, value in kwargs.items() if value is not None}
                model = model.bind_tools(tools, **options)
            # 안쪽 모델 호출은 LangSmith에 따로 남기지 않는다. 남기면 같은 호출의 토큰이 두 번 더해진다
            with tracing_context(enabled=False):
                message = model.invoke(messages, stop=stop)
                # OpenAI가 응답을 중간에 끊으면(status incomplete) 판단 없이 끝나므로 한 번만 다시 부른다
                if message.response_metadata.get("status") == "incomplete":
                    message = model.invoke(messages, stop=stop)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"input_digest": digest, "message": message_to_dict(message)},
                                       ensure_ascii=False, indent=2), encoding="utf-8")
        return ChatResult(generations=[ChatGeneration(message=message)])
