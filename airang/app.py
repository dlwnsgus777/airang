import sqlite3

import httpx
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from airang.assistant.agent import build_model
from airang.assistant.runner import Assistant
from airang.assistant.tools import AssistantDeps
from airang.config import Settings
from airang.store import Store
from airang.tools.crowd import load_places
from airang.tools.recorder import Recorder

CHECKPOINT_SERDE = JsonPlusSerializer(allowed_msgpack_modules=[
    ("airang.assistant.judgement", "Action"), ("airang.assistant.judgement", "Judgement"),
    ("airang.assistant.judgement", "Evidence")])


def build_app(settings: Settings, callbacks=(), recorder: Recorder | None = None) -> Assistant:
    if recorder is None:
        if settings.mode == "real":
            recorder = Recorder(settings.mode, httpx.Client(), root=settings.runs_dir / "api")
        else:
            recorder = Recorder(settings.mode, httpx.Client())
    deps = AssistantDeps(store=Store(settings.db_path), recorder=recorder, settings=settings,
                         places=tuple(load_places()))
    checkpointer = SqliteSaver(sqlite3.connect(settings.checkpoint_path, check_same_thread=False),
                               serde=CHECKPOINT_SERDE)
    return Assistant(deps, checkpointer,
                     lambda thread_id, step: build_model(settings, settings.mode, settings.llm_dir / thread_id / step),
                     callbacks)
