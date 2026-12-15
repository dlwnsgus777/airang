import json
from pathlib import Path

import httpx
import pytest

import airang.app
from airang.app import build_app
from airang.config import Settings
from airang.tools.recorder import Recorder

REPLAY_RESPONSE = Path("fixtures/api/seoul/POI009.json")


def _settings(tmp_path, mode):
    return Settings(AIRANG_MODE=mode, AIRANG_DB_PATH=tmp_path / "airang.db",
                    AIRANG_CHECKPOINT_PATH=tmp_path / "checkpoints.db", AIRANG_LLM_DIR=tmp_path / "llm",
                    AIRANG_RUNS_DIR=tmp_path / "runs")


def _answer_every_request_with(monkeypatch, body):
    real_client = httpx.Client

    def client(*args, **kwargs):
        return real_client(transport=httpx.MockTransport(lambda it: httpx.Response(200, json=body)))

    monkeypatch.setattr(airang.app.httpx, "Client", client)


def test_실제_모드_앱이_받은_외부_API_응답은_실행_기록_폴더에_저장하고_재생용_응답_폴더는_바꾸지_않는다(tmp_path, monkeypatch):
    # arrange
    received = {"CITYDATA": {"AREA_NM": "실제 응답"}}
    _answer_every_request_with(monkeypatch, received)
    replay_before = REPLAY_RESPONSE.read_bytes()
    app = build_app(_settings(tmp_path, "real"))

    try:
        # act
        app._deps.recorder.get_json("seoul/POI009.json", "https://example.test/citydata")

        # assert
        replay_after = REPLAY_RESPONSE.read_bytes()
    finally:
        if REPLAY_RESPONSE.read_bytes() != replay_before:
            REPLAY_RESPONSE.write_bytes(replay_before)
    assert replay_after == replay_before
    assert json.loads((tmp_path / "runs" / "api" / "seoul" / "POI009.json").read_text(encoding="utf-8")) == received


def test_재생_모드_앱은_재생용_응답_폴더의_응답을_읽는다(tmp_path):
    # arrange
    app = build_app(_settings(tmp_path, "replay"))

    # act
    response = app._deps.recorder.get_json("seoul/POI009.json", None)

    # assert
    assert response == json.loads(REPLAY_RESPONSE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("mode", ["real", "replay"])
def test_앱에_넘긴_recorder는_모드와_상관없이_그대로_쓴다(tmp_path, mode):
    # arrange
    given = Recorder(mode, httpx.Client(), root=tmp_path / "given")

    # act
    app = build_app(_settings(tmp_path, mode), recorder=given)

    # assert
    assert app._deps.recorder is given
