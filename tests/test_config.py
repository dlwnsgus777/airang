import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from airang.config import MissingKeyError, Settings, load_settings

ENV_NAMES = [
    "GOOGLE_API_KEY",
    "NAVER_CLIENT_ID",
    "NAVER_CLIENT_SECRET",
    "SEOUL_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "AIRANG_MODE",
    "AIRANG_MODEL",
    "AIRANG_MAX_MODEL_CALLS",
    "AIRANG_DB_PATH",
    "LANGSMITH_PROJECT",
]

ENV_EXAMPLE = Path(__file__).parent.parent / ".env.example"


@pytest.fixture
def env_file(monkeypatch, tmp_path):
    """환경변수를 비우고, 테스트마다 내용을 채울 빈 .env 파일을 준다."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


def test_키가_하나도_없어도_재생_모드로_설정을_읽는다(env_file):
    settings = load_settings(env_file)

    assert settings.mode == "replay"
    assert settings.google_api_key is None


def test_비어_있는_키를_쓰려고_하면_어떤_환경변수가_없는지_알려_준다(env_file, monkeypatch):
    with pytest.raises(MissingKeyError, match="NAVER_CLIENT_ID"):
        load_settings(env_file).require("naver_client_id")

    monkeypatch.setenv("NAVER_CLIENT_ID", "")
    with pytest.raises(MissingKeyError, match="NAVER_CLIENT_ID"):
        load_settings(env_file).require("naver_client_id")

    monkeypatch.setenv("NAVER_CLIENT_ID", "abc")
    assert load_settings(env_file).require("naver_client_id") == "abc"


def test_설정을_출력해도_키_문자열이_보이지_않는다(env_file, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "secret-value")

    settings = load_settings(env_file)

    assert "secret-value" not in repr(settings)
    assert "secret-value" not in str(settings)


def test_실행_모드는_replay와_real만_받는다(env_file, monkeypatch):
    assert load_settings(env_file).mode == "replay"

    monkeypatch.setenv("AIRANG_MODE", "real")
    assert load_settings(env_file).mode == "real"

    monkeypatch.setenv("AIRANG_MODE", "live")
    with pytest.raises(ValidationError):
        load_settings(env_file)


def test_모델_호출_상한은_1_이상이다(env_file, monkeypatch):
    assert load_settings(env_file).max_model_calls == 20

    monkeypatch.setenv("AIRANG_MAX_MODEL_CALLS", "0")
    with pytest.raises(ValidationError):
        load_settings(env_file)

    monkeypatch.setenv("AIRANG_MAX_MODEL_CALLS", "1")
    assert load_settings(env_file).max_model_calls == 1


def test_env_파일의_값이_환경변수로_올라가고_이미_있는_환경변수가_우선한다(env_file, monkeypatch):
    env_file.write_text("LANGSMITH_PROJECT=from-file\nAIRANG_MODE=replay\n", encoding="utf-8")
    monkeypatch.setenv("AIRANG_MODE", "real")

    settings = load_settings(env_file)

    assert os.environ["LANGSMITH_PROJECT"] == "from-file"
    assert settings.mode == "real"


def test_DB_파일_경로는_기본이_airang_db이고_AIRANG_DB_PATH로_바꿀_수_있다(env_file, monkeypatch):
    assert load_settings(env_file).db_path == Path("airang.db")

    monkeypatch.setenv("AIRANG_DB_PATH", "/tmp/scenario.db")
    assert load_settings(env_file).db_path == Path("/tmp/scenario.db")


def test_env_example에_DB_파일_경로의_기본값이_있다():
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()

    assert "AIRANG_DB_PATH=airang.db" in lines


def test_모델_기본값은_gemini_3_5_flash다(env_file):
    # arrange: env_file fixture가 AIRANG_MODEL을 지운다

    # act
    settings = Settings()

    # assert
    assert settings.model == "gemini-3.5-flash"


def test_env_example의_모델_기본값은_gemini_3_5_flash다():
    # arrange
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()

    # act
    model_lines = [it for it in lines if it.startswith("AIRANG_MODEL=")]

    # assert
    assert model_lines == ["AIRANG_MODEL=gemini-3.5-flash"]
