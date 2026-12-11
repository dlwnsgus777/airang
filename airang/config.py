from datetime import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 기본 예약 시각. 요일은 월요일=0 (datetime.weekday 기준)
DEFAULT_SEARCH_WEEKDAY = 2  # 수요일
DEFAULT_SEARCH_TIME = time(20, 0)
DEFAULT_RECOMMEND_WEEKDAY = 5  # 토요일
DEFAULT_RECOMMEND_TIME = time(8, 0)


class MissingKeyError(RuntimeError):
    """쓰려는 키가 .env에 없을 때 난다."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    google_api_key: SecretStr | None = None
    naver_client_id: SecretStr | None = None
    naver_client_secret: SecretStr | None = None
    seoul_api_key: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None

    mode: Literal["replay", "real"] = Field("replay", validation_alias="AIRANG_MODE")
    model: str = Field("gemini-3.5-flash", validation_alias="AIRANG_MODEL")
    max_model_calls: int = Field(20, ge=1, validation_alias="AIRANG_MAX_MODEL_CALLS")
    db_path: Path = Field(Path("airang.db"), validation_alias="AIRANG_DB_PATH")
    checkpoint_path: Path = Field(Path("airang-checkpoints.db"), validation_alias="AIRANG_CHECKPOINT_PATH")
    llm_dir: Path = Field(Path("fixtures/llm"), validation_alias="AIRANG_LLM_DIR")
    runs_dir: Path = Field(Path("runs"), validation_alias="AIRANG_RUNS_DIR")

    def require(self, field: str) -> str:
        value: SecretStr | None = getattr(self, field)
        # 키가 비어 있으면 쓰는 순간 어떤 환경변수가 없는지 알린다
        if value is None or not value.get_secret_value():
            raise MissingKeyError(f"{field.upper()} 값이 비어 있습니다. .env에 넣어 주세요.")
        return value.get_secret_value()


def load_settings(env_file: Path = Path(".env")) -> Settings:
    # LangSmith와 langchain-google-genai가 읽도록 .env를 환경변수로 올린다
    load_dotenv(env_file, override=False)
    return Settings()
