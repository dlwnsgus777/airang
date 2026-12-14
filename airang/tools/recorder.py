import json
from pathlib import Path
from typing import Literal

import httpx

TIMEOUT_SECONDS = 10


class ReplayMissingError(RuntimeError):
    """재생 모드에서 저장된 응답 파일이 없을 때 난다."""


class Recorder:
    def __init__(self, mode: Literal["replay", "real"], http: httpx.Client,
                 root: Path = Path("fixtures/api")):
        self.mode = mode
        self._http = http
        self._root = root

    def get_json(self, record: str, url: str | None, params: dict | None = None,
                 headers: dict | None = None) -> dict:
        path = self._root / record
        if self.mode == "replay":
            if not path.exists():
                # 비서가 고르는 좌표처럼 미리 알 수 없는 파일은 폴더의 기본 응답을 쓴다
                path = path.parent / "default.json"
            if not path.exists():
                raise ReplayMissingError(f"저장된 응답이 없습니다: {record}")
            return json.loads(path.read_text(encoding="utf-8"))

        data = self.fetch_json(url, params, headers)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data

    def fetch_json(self, url: str, params: dict, headers: dict) -> dict:
        response = self._http.get(url, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
