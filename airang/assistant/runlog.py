import json
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

RESULT_LIMIT = 500


def write_run(folder: Path, result, now: datetime, input_text: str) -> Path:
    path = folder / f"{result.thread_id}-{result.step}.md"
    lines = [f"# 실행 {result.thread_id} / {result.step}", "", f"- 지금: {now:%Y-%m-%d %H:%M}",
             f"- 입력: {input_text}", "", "## 도구 호출과 결과", ""]
    tokens = 0
    for it in result.messages:
        if isinstance(it, AIMessage):
            tokens += (it.usage_metadata or {}).get("total_tokens", 0)
            lines += [f"- 호출 `{call['name']}` {json.dumps(call['args'], ensure_ascii=False)}" for call in it.tool_calls]
        elif isinstance(it, ToolMessage):
            lines.append(f"  - 결과 `{it.name}`: {_short(str(it.content))}")
    lines += ["", "## 모델 판단", "", _judgement_text(result.judgement), "", "## 코드 검사", ""]
    lines += [f"- {it.rule}: {it.detail}" for it in result.corrections] or ["- 고친 것 없음"]
    lines += ["", "## 질문", ""]
    lines += [f"- [{it.approval_id}] {it.kind} {it.place_name}: {it.message}" for it in result.questions] or ["- 없음"]
    lines += ["", "## 결과", "", f"- 최종 행동: {_final_action(result)}",
              f"- 완료: {'예' if result.completed else '아니오 — ' + (result.incomplete_reason or '')}",
              f"- 토큰 수: {tokens}"]
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _short(text: str) -> str:
    return text if len(text) <= RESULT_LIMIT else text[:RESULT_LIMIT] + "…"


def _judgement_text(judgement) -> str:
    if judgement is None:
        return "- 없음"
    return "\n".join([f"- 행동: {judgement.action}", f"- 이유: {judgement.reason}", f"- 메시지: {judgement.message}",
                      f"- 장소: {judgement.place}", f"- 도착 시각: {judgement.arrival_at}"])


def _final_action(result) -> str:
    if result.questions:
        return "승인 대기"
    if result.judgement is not None:
        return str(result.judgement.action)
    if result.stopped_reason:
        return result.stopped_reason
    return "없음"
