from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from deepagents import create_deep_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, ModelCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI

from airang.assistant.judgement import Correction, Judgement, ReviewContext, review_judgement
from airang.assistant.model import RecordedChatModel
from airang.assistant.prompt import SYSTEM_PROMPT
from airang.assistant.tools import APPROVAL_TOOLS, AssistantDeps, ToolLog, build_tools, parse_arrival
from airang.config import Settings
from airang.domain import require_kst, weekend_of

WEEKDAYS = "월화수목금토일"
LIMIT_REACHED = "모델 호출 상한 도달"


@dataclass(frozen=True)
class RunResult:
    judgement: Judgement | None
    corrections: tuple[Correction, ...]
    tool_log: ToolLog
    stopped_reason: str | None
    messages: list


# 첫 호출을 포함한 횟수. 기본값 6이면 하루 한도 초과(429)에도 약 30초를 다시 시도하다 알린다
MODEL_ATTEMPTS = 2


def build_model(settings: Settings, mode: Literal["replay", "real"], folder: Path) -> RecordedChatModel:
    inner = None
    if mode == "real":
        inner = ChatGoogleGenerativeAI(model=settings.model, api_key=settings.require("google_api_key"),
                                       max_retries=MODEL_ATTEMPTS)
    return RecordedChatModel(mode=mode, folder=folder, inner=inner)


def build_agent(model: BaseChatModel, deps: AssistantDeps, now: datetime, log: ToolLog, *,
                checkpointer=None, approval: bool = False):
    middleware = [ModelCallLimitMiddleware(run_limit=deps.settings.max_model_calls, exit_behavior="end")]
    if approval:
        middleware.append(HumanInTheLoopMiddleware({name: True for name in APPROVAL_TOOLS},
                                                   interrupt_mode="per_call"))
    return create_deep_agent(
        model=model,
        tools=build_tools(deps, now, log),
        system_prompt=SYSTEM_PROMPT,
        response_format=ToolStrategy(Judgement),
        middleware=middleware,
        checkpointer=checkpointer,
    )


def run_agent(message: str, now: datetime, deps: AssistantDeps, model: BaseChatModel) -> RunResult:
    now = require_kst(now)
    log = ToolLog()
    agent = build_agent(model, deps, now, log)
    state = agent.invoke({"messages": [{"role": "user", "content": user_text(message, now)}]})
    messages = state["messages"]
    judgement = state.get("structured_response")
    if judgement is None:
        return RunResult(None, (), log, stopped_reason(messages), messages)
    reviewed, corrections = review_judgement(judgement, _context(judgement, now, deps, log))
    return RunResult(reviewed, corrections, log, None, messages)


def user_text(message: str, now: datetime) -> str:
    return f"지금: {now:%Y-%m-%d %H:%M} ({WEEKDAYS[now.weekday()]})\n{message}"


NOTICE_EMPTY = "알림장이 비어 있습니다."


def notice_message(text: str) -> str:
    return f"알림장:\n{text.strip()}"


def stopped_reason(messages: list) -> str:
    last = str(messages[-1].content)
    return LIMIT_REACHED if last.startswith("Model call limits exceeded") else "판단 없이 끝남"


def _context(judgement: Judgement, now: datetime, deps: AssistantDeps, log: ToolLog) -> ReviewContext:
    store = deps.store
    candidate = store.get_candidate(judgement.place) if judgement.place else None
    try:
        sent = store.sent_recommendations(weekend_of(parse_arrival(judgement.arrival_at or "").date()))
    except ValueError:
        sent = []
    return ReviewContext(now, store.get_profile(), candidate, tuple(log.crowd), store.busy_weekends(), sent)
