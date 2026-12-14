import sqlite3
from datetime import datetime

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from airang.assistant.judgement import Action, Judgement
from airang.assistant.runlog import write_run
from airang.assistant.questions import Question
from airang.assistant.runner import REMINDER_MISSING, Assistant, StepResult
from airang.config import Settings
from airang.domain import KST, ApprovalKind
from tests.test_agent import _deps
from tests.test_runner import _model_for

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=KST)


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _usage(total):
    return {"input_tokens": total // 2, "output_tokens": total - total // 2, "total_tokens": total}


def _step(messages=(), judgement=None, questions=(), completed=True, incomplete_reason=None):
    return StepResult("thread-1", "start", judgement, (), tuple(questions), None, completed, incomplete_reason,
                      list(messages), None)


def _question():
    return Question(3, ApprovalKind.CANDIDATE_ADD, "서울숲", "서울숲을 후보에 넣을까요?")


def test_도구_호출과_판단이_있는_단계는_실행_ID와_단계_이름의_파일에_각_항목과_토큰_합을_남긴다(tmp_path):
    messages = [
        AIMessage(content="", tool_calls=[{"name": "check_crowd", "args": {"place_name": "광화문·덕수궁"},
                                           "id": "call_1"}], usage_metadata=_usage(10)),
        ToolMessage(content="약간 붐빔", name="check_crowd", tool_call_id="call_1"),
        AIMessage(content="", usage_metadata=_usage(20)),
    ]
    judgement = Judgement(action=Action.ANSWER, reason="부모가 혼잡도를 물었다", message="11시에는 약간 붐벼요.")

    path = write_run(tmp_path / "runs", _step(messages, judgement), NOW, "오늘 광화문 사람 많아?")

    text = path.read_text(encoding="utf-8")
    assert path == tmp_path / "runs" / "thread-1-start.md"
    for heading in ("# 실행 thread-1 / start", "## 도구 호출과 결과", "## 모델 판단", "## 코드 검사", "## 질문", "## 결과"):
        assert heading in text
    assert "오늘 광화문 사람 많아?" in text
    assert "check_crowd" in text
    assert "- 최종 행동: 답변" in text
    assert "- 완료: 예" in text
    assert "- 토큰 수: 30" in text


def test_질문만_있는_단계의_최종_행동은_승인_대기다(tmp_path):
    path = write_run(tmp_path / "runs", _step(questions=[_question()]), NOW, "주변에 갈 만한 곳 물어봐 줘")

    text = path.read_text(encoding="utf-8")
    assert "서울숲을 후보에 넣을까요?" in text
    assert "- 최종 행동: 승인 대기" in text


def test_미완료_단계는_완료_아니오와_그_이유를_남긴다(tmp_path):
    step = _step(completed=False, incomplete_reason=REMINDER_MISSING)

    path = write_run(tmp_path / "runs", step, NOW, "[등록] 서울숲")

    assert f"- 완료: 아니오 — {REMINDER_MISSING}" in path.read_text(encoding="utf-8")


def test_500자를_넘는_도구_결과는_500자로_자르고_말줄임표를_붙인다(tmp_path):
    messages = [
        AIMessage(content="", tool_calls=[{"name": "search_blog_posts", "args": {"query": "서울숲"},
                                           "id": "call_1"}]),
        ToolMessage(content="가" * 600, name="search_blog_posts", tool_call_id="call_1"),
    ]

    path = write_run(tmp_path / "runs", _step(messages), NOW, "서울숲 후기 찾아 줘")

    text = path.read_text(encoding="utf-8")
    assert "가" * 500 + "…" in text
    assert "가" * 501 not in text


def test_비서의_단계_결과는_설정한_기록_폴더에_남긴_실행_기록_파일을_가리킨다(tmp_path):
    runs_dir = tmp_path / "runs"
    deps = _deps(tmp_path, Settings(seoul_api_key="test-key", AIRANG_RUNS_DIR=runs_dir))
    checkpointer = SqliteSaver(sqlite3.connect(tmp_path / "checkpoints.db", check_same_thread=False))
    assistant = Assistant(deps, checkpointer, _model_for)

    result = assistant.start("주변에 갈 만한 곳을 후보로 물어봐 줘", NOW, "thread-1")

    assert result.run_file == runs_dir / "thread-1-start.md"
    assert result.run_file.exists()
