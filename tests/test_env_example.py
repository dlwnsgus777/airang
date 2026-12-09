from pathlib import Path

ENV_EXAMPLE = Path(__file__).parent.parent / ".env.example"

SECRET_KEYS = [
    "GOOGLE_API_KEY",
    "LANGSMITH_API_KEY",
    "NAVER_CLIENT_ID",
    "NAVER_CLIENT_SECRET",
    "SEOUL_API_KEY",
    "TELEGRAM_BOT_TOKEN",
]


def read_env_example() -> dict[str, str]:
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    pairs = [it.split("=", 1) for it in lines if it and not it.startswith("#")]
    return {key.strip(): value.strip() for key, value in pairs}


def test_env_example에는_모든_키_이름이_있고_비밀_값은_비어_있다():
    entries = read_env_example()

    for key in SECRET_KEYS:
        assert key in entries
        assert entries[key] == ""
