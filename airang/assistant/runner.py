from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from langchain.agents.middleware.types import AgentState
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import StateGraph
from langgraph.types import Command

from airang.assistant.agent import build_agent, review_context, stopped_reason, user_text
from airang.assistant.approvals import ApprovalChecker
from airang.assistant.judgement import Correction, Judgement, review_judgement
from airang.assistant.questions import Question
from airang.assistant.runlog import write_run
from airang.assistant.tools import AssistantDeps, ToolLog
from airang.domain import (
    RUN_GRACE,
    Alert,
    Answer,
    ApprovalExpiredError,
    ApprovalKind,
    FamilyProfile,
    QuestionNotFoundError,
    QuestionsPendingError,
    Reminder,
    Schedule,
    WrongAnswerError,
    check_scheduled_run,
    require_kst,
)
from airang.tools.blog import BlogResult
from airang.tools.crowd import CrowdResult, Place, get_crowd

SEARCH_MESSAGE = ("주중 탐색 시각입니다. check_weather로 이번 토요일 12:00 날씨를 먼저 보고, 날씨는 검색어를 정하는 데만 쓰고 답변에 적지 마세요. "
                  "사는 곳 주변에서 아이와 갈 만한 곳을 블로그에서 찾아 부모에게 보여 주세요. "
                  "후보는 묻지 말고, 가 보고 싶은 곳이 있으면 말해 달라고 해 주세요.")
RECOMMEND_MESSAGE = "토요일 추천 시각입니다. 후보의 도착 시각 혼잡도와 날씨를 보고 추천하거나 보류하거나 침묵해 주세요."
EXPIRED_DEPARTURE = "이미 지난 시각입니다."
REMINDER_MISSING = "추천을 승인했는데 출발 알림이 등록되지 않았습니다."
ALERT_MISSING = "일정 알림 등록을 승인했는데 알림이 등록되지 않았습니다."


@dataclass(frozen=True)
class StepResult:
    thread_id: str
    step: str
    judgement: Judgement | None
    corrections: tuple[Correction, ...]
    questions: tuple[Question, ...]
    stopped_reason: str | None
    completed: bool
    incomplete_reason: str | None
    messages: list
    run_file: Path | None
    blog_results: tuple[BlogResult, ...] = ()


class Assistant:
    def __init__(self, deps: AssistantDeps, checkpointer, model_for: Callable[[str, str], BaseChatModel],
                 callbacks=()):
        self._deps = deps
        self._checkpointer = checkpointer
        self._model_for = model_for
        self._callbacks = list(callbacks)
        self._approvals = ApprovalChecker(deps)
        graph = StateGraph(AgentState)
        graph.add_node("noop", lambda state: {})
        graph.set_entry_point("noop")
        self._reader = graph.compile(checkpointer=checkpointer)

    def start(self, message: str, now: datetime, thread_id: str) -> StepResult:
        return self._send(message, require_kst(now), thread_id, step="start", before=0)

    def say(self, message: str, now: datetime, thread_id: str) -> StepResult:
        now = require_kst(now)
        waiting = [it.approval_id for it in self.open_questions(now, thread_id)]
        if waiting:
            numbers = ", ".join(str(it) for it in waiting)
            raise QuestionsPendingError(f"먼저 [질문 {numbers}]에 답해 주세요.")
        history = self._history(thread_id)
        sent = sum(isinstance(it, HumanMessage) for it in history)
        return self._send(message, now, thread_id, step=f"turn-{sent + 1}", before=len(history))

    def answer(self, approval_id: int, answer: Answer, now: datetime) -> StepResult:
        now = require_kst(now)
        store = self._deps.store
        approval = store.get_approval(approval_id)
        paused = store.get_paused_call(approval_id)
        if approval is None or paused is None:
            raise QuestionNotFoundError(f"없는 질문입니다: {approval_id}")
        if not answer.fits(approval.kind):
            raise WrongAnswerError(f"{approval.kind} 질문에는 [{answer}]를 누를 수 없습니다.")
        try:
            approval.approve(now) if answer.approves else approval.reject(now)
        except ApprovalExpiredError:
            if approval.kind in (ApprovalKind.DEPARTURE, ApprovalKind.SCHEDULE_ALERT):
                raise ApprovalExpiredError(EXPIRED_DEPARTURE)
            raise
        store.save_approval(approval)
        if not answer.approves and approval.kind != ApprovalKind.SCHEDULE_ALERT:
            self._apply_rejection(paused.place_name, answer, now)
        step = f"answer-{approval_id}"
        log = ToolLog()
        agent = self._agent(paused.thread_id, step, now, log)
        config = self._run_config(paused.thread_id)
        before = len(agent.get_state(config).values["messages"])
        decision = {"type": "approve"} if answer.approves else {"type": "reject", "message": f"부모 답: {answer}"}
        state = agent.invoke(Command(resume={paused.interrupt_id: decision}), config)
        result = self._settle(agent, config, state, now, before=before, thread_id=paused.thread_id, step=step)
        result = replace(result, blog_results=tuple(log.blog))
        if answer == Answer.REGISTER:
            if approval.kind == ApprovalKind.DEPARTURE and not store.has_reminder_for_approval(approval):
                result = replace(result, completed=False, incomplete_reason=REMINDER_MISSING)
            elif approval.kind == ApprovalKind.SCHEDULE_ALERT and not store.has_alert_for_approval(approval.id):
                result = replace(result, completed=False, incomplete_reason=ALERT_MISSING)
        return self._recorded(result, now, f"[{answer}] {paused.place_name}")

    def scheduled(self, kind: str, now: datetime) -> StepResult:
        now = require_kst(now)
        store = self._deps.store
        thread_id = self.new_thread_id(now, kind)
        verdict = check_scheduled_run(store.get_profile(), store.get_schedule())
        if not verdict.allowed:
            result = StepResult(thread_id, "start", None, (), (), verdict.reason, True, None, [], None)
            return self._recorded(result, now, kind)
        if kind == "search":
            return self._send(SEARCH_MESSAGE, now, thread_id, step="start", before=0, ask_candidates=False)
        return self.start(RECOMMEND_MESSAGE, now, thread_id)

    def due_runs(self, now: datetime) -> list[str]:
        """돌 차례인 예약 실행 종류를 돌려준다. 비서를 부르기 전에 기록해 실패해도 되풀이하지 않는다."""
        due = self._due_slots(require_kst(now))
        for kind, slot in due.items():
            self._deps.store.save_last_run(kind, slot)
        return list(due)

    def has_due(self, now: datetime) -> bool:
        now = require_kst(now)
        store = self._deps.store
        return (bool(self._due_slots(now))
                or any(it.departure_at <= now for it in store.list_scheduled_reminders())
                or any(it.notify_at <= now for it in store.list_scheduled_alerts()))

    def new_thread_id(self, now: datetime, kind: str) -> str:
        base = f"{now:%Y%m%d-%H%M}-{kind}"
        thread_id, n = base, 1
        while self._checkpointer.get_tuple(_config(thread_id)) is not None:
            n += 1
            thread_id = f"{base}-{n}"
        return thread_id

    def open_questions(self, now: datetime, thread_id: str | None = None) -> list[Question]:
        return [Question(approval.id, approval.kind, call.place_name, call.message, self._approvals.source(approval))
                for approval, call in self._deps.store.list_open_questions(now)
                if thread_id is None or call.thread_id == thread_id]

    def due_reminders(self, now: datetime) -> list[Reminder]:
        now = require_kst(now)
        store = self._deps.store
        due = [it for it in store.list_scheduled_reminders() if it.departure_at <= now]
        for it in due:
            it.mark_sent()
            store.save_reminder(it)
            candidate = store.get_candidate(it.place_key) or store.propose(self._place_name(it.place_key), "부모")
            candidate.mark_visited(it.departure_at)
            store.save_candidate(candidate)
        return due

    def due_alerts(self, now: datetime) -> list[Alert]:
        now = require_kst(now)
        store = self._deps.store
        due = [it for it in store.list_scheduled_alerts() if it.notify_at <= now]
        shown = [replace(it) for it in due]
        for it in due:
            it.fire(now)
            store.save_alert(it)
        return shown

    def crowd_now(self, place_name: str, now: datetime) -> CrowdResult:
        deps = self._deps
        return get_crowd(place_name, require_kst(now), deps.places, deps.recorder, deps.settings)

    def profile(self) -> FamilyProfile | None:
        return self._deps.store.get_profile()

    def save_profile(self, profile: FamilyProfile) -> None:
        self._deps.store.save_profile(profile)

    def crowd_places(self) -> tuple[Place, ...]:
        return self._deps.places

    def save_schedule(self, schedule: Schedule) -> None:
        self._deps.store.save_schedule(schedule)

    def _due_slots(self, now: datetime) -> dict[str, datetime]:
        store = self._deps.store
        return {kind: slot for kind, slot in store.get_schedule().latest_runs(now).items()
                if now - slot <= RUN_GRACE and (store.get_last_run(kind) or slot - RUN_GRACE) < slot}

    def _recorded(self, result: StepResult, now: datetime, input_text: str) -> StepResult:
        return replace(result, run_file=write_run(self._deps.settings.runs_dir, result, now, input_text))

    def _apply_rejection(self, place_name: str, answer: Answer, now: datetime) -> None:
        store = self._deps.store
        candidate = store.get_candidate(place_name) or store.propose(place_name, "부모")
        if answer == Answer.PASS:
            candidate.pass_until(store.get_schedule().next_search_at(now))
        else:
            candidate.never_again()
        store.save_candidate(candidate)
        store.add_memory(f"{candidate.name}은 {answer}", now)

    def _place_name(self, place_key: str) -> str:
        store = self._deps.store
        approval = store.find_approved(ApprovalKind.DEPARTURE, place_key)
        paused = store.get_paused_call(approval.id) if approval is not None else None
        return paused.place_name if paused is not None else place_key

    def _send(self, message: str, now: datetime, thread_id: str, step: str, before: int,
              ask_candidates: bool = True) -> StepResult:
        log = ToolLog()
        agent = self._agent(thread_id, step, now, log)
        config = self._run_config(thread_id)
        state = agent.invoke({"messages": [{"role": "user", "content": user_text(message, now)}]}, config)
        result = self._settle(agent, config, state, now, before=before, thread_id=thread_id, step=step,
                              ask_candidates=ask_candidates)
        return self._recorded(replace(result, blog_results=tuple(log.blog)), now, message)

    def _run_config(self, thread_id: str) -> dict:
        return {**_config(thread_id), "callbacks": self._callbacks}

    def _history(self, thread_id: str) -> list:
        return self._reader.get_state(_config(thread_id)).values.get("messages", [])

    def _agent(self, thread_id: str, step: str, now: datetime, log: ToolLog):
        return build_agent(self._model_for(thread_id, step), self._deps, now, log,
                           checkpointer=self._checkpointer, approval=True)

    def _settle(self, agent, config, state, now: datetime, before: int, thread_id: str, step: str,
                ask_candidates: bool = True) -> StepResult:
        store = self._deps.store
        questions = []
        while True:
            calls = next((it.tool_calls for it in reversed(state["messages"])
                          if isinstance(it, AIMessage) and it.tool_calls), [])
            position = {call["id"]: index for index, call in enumerate(calls)}
            interrupts = sorted((it for it in state.get("__interrupt__", [])
                                 if store.get_paused_call_by_interrupt(it.id) is None),
                                key=lambda it: position.get(it.value["tool_call_id"], len(position)))
            blocked = {}
            for it in interrupts:
                reason, question = self._approvals.check(it, state, now, thread_id, ask_candidates)
                if reason is not None:
                    blocked[it.id] = {"type": "reject", "message": f"코드 검사로 묻지 않음: {reason}"}
                else:
                    questions.append(question)
            if not blocked:
                break
            state = agent.invoke(Command(resume=blocked), config)
        questions = tuple(questions)
        interrupts = state.get("__interrupt__", [])
        messages = state["messages"][before:]
        judgement = state.get("structured_response")
        if interrupts or judgement is None:
            stopped = None if interrupts else stopped_reason(state["messages"])
            return StepResult(thread_id, step, None, (), questions, stopped, True, None, messages, None)
        log = ToolLog.from_messages(state["messages"])
        reviewed, corrections = review_judgement(judgement, review_context(judgement, now, self._deps, log))
        return StepResult(thread_id, step, reviewed, corrections, questions, None, True, None, messages, None)


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}
