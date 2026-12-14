from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

from langchain.agents.middleware.types import AgentState
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import StateGraph
from langgraph.types import Command

from airang.assistant.agent import WEEKDAYS, _context, build_agent, stopped_reason, user_text
from airang.assistant.judgement import Action, Correction, Judgement, review_judgement
from airang.assistant.runlog import write_run
from airang.assistant.tools import AssistantDeps, ToolLog
from airang.tools.blog import BlogResult
from airang.tools.crowd import CrowdResult, Place
from airang.tools.weather import WeatherResult, WeatherStatus
from airang.domain import (Answer, ApprovalExpiredError, ApprovalKind, ApprovalRequest, CandidateStatus, FamilyProfile, Reminder,
                           Alert, alert_key, alert_time,
                           Schedule,
                           check_scheduled_run,
                           QuestionsPendingError, SentRecommendation, WrongAnswerError, normalize_place_name, parse_arrival,
                           require_kst, weekend_of)
from airang.store import PausedCall

SEARCH_MESSAGE = ("주중 탐색 시각입니다. 사는 곳 주변에서 아이와 갈 만한 곳을 블로그에서 찾아 부모에게 보여 주세요. "
                  "후보는 묻지 말고, 가 보고 싶은 곳이 있으면 말해 달라고 해 주세요.")
SEARCH_NO_CANDIDATE = "정기 탐색에서는 후보를 묻지 않음"
RECOMMEND_MESSAGE = "토요일 추천 시각입니다. 후보의 도착 시각 혼잡도와 날씨를 보고 추천하거나 보류하거나 침묵해 주세요."
EXPIRED_DEPARTURE = "이미 지난 시각입니다."
REMINDER_MISSING = "추천을 승인했는데 출발 알림이 등록되지 않았습니다."
ALERT_MISSING = "일정 알림 등록을 승인했는데 알림이 등록되지 않았습니다."


@dataclass(frozen=True)
class Question:
    approval_id: int
    kind: ApprovalKind
    place_name: str
    message: str
    source: str | None = None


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
            raise KeyError(f"없는 질문입니다: {approval_id}")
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
            if approval.kind == ApprovalKind.DEPARTURE and not self._reminder_saved(approval):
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

    def new_thread_id(self, now: datetime, kind: str) -> str:
        base = f"{now:%Y%m%d-%H%M}-{kind}"
        thread_id, n = base, 1
        while self._checkpointer.get_tuple(_config(thread_id)) is not None:
            n += 1
            thread_id = f"{base}-{n}"
        return thread_id

    def open_questions(self, now: datetime, thread_id: str | None = None) -> list[Question]:
        return [Question(approval.id, approval.kind, call.place_name, call.message, self._source(approval))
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

    def profile(self) -> FamilyProfile | None:
        return self._deps.store.get_profile()

    def save_profile(self, profile: FamilyProfile) -> None:
        self._deps.store.save_profile(profile)

    def crowd_places(self) -> tuple[Place, ...]:
        return self._deps.places

    def save_schedule(self, schedule: Schedule) -> None:
        self._deps.store.save_schedule(schedule)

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

    def _source(self, approval: ApprovalRequest) -> str | None:
        if approval.kind != ApprovalKind.CANDIDATE_ADD:
            return None
        candidate = self._deps.store.get_candidate(approval.target)
        return candidate.source if candidate is not None else None

    def _place_name(self, place_key: str) -> str:
        store = self._deps.store
        approval = store.find_approved(ApprovalKind.DEPARTURE, place_key)
        paused = store.get_paused_call(approval.id) if approval is not None else None
        return paused.place_name if paused is not None else place_key

    def _reminder_saved(self, approval: ApprovalRequest) -> bool:
        return any(it.place_key == approval.target and it.departure_at == approval.expires_at
                   for it in self._deps.store.list_scheduled_reminders())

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
                reason, question = self._check_question(it, state, now, thread_id, ask_candidates)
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
        reviewed, corrections = review_judgement(judgement, _context(judgement, now, self._deps, log))
        return StepResult(thread_id, step, reviewed, corrections, questions, None, True, None, messages, None)

    def _check_question(self, interrupt, state, now: datetime, thread_id: str,
                        ask_candidates: bool) -> tuple[str | None, Question | None]:
        args = interrupt.value["args"]
        name = interrupt.value["name"]
        if name == "schedule_alert":
            place_name = args["text"]
            reason, approval, message = self._alert_approval(args, now)
        elif name == "schedule_departure":
            place_name = args["place_name"]
            reason, approval, message = self._departure_approval(args, state, now)
        elif not ask_candidates:
            return SEARCH_NO_CANDIDATE, None
        else:
            place_name = args["place_name"]
            reason, approval, message = self._candidate_approval(args, now, state["messages"])
        if reason is not None:
            return reason, None
        store = self._deps.store
        store.save_approval(approval)
        store.save_paused_call(PausedCall(approval.id, thread_id, interrupt.id, place_name, message))
        return None, Question(approval.id, approval.kind, place_name, message, self._source(approval))

    def _alert_approval(self, args, now: datetime) -> tuple[str | None, ApprovalRequest | None, str]:
        store = self._deps.store
        try:
            due_date = date.fromisoformat(args["due_date"])
            alert_at = parse_arrival(args["alert_at"]) if args.get("alert_at") else None
        except ValueError:
            return "날짜·시각 형식 오류", None, ""
        weekly = bool(args.get("weekly"))
        notify_at = alert_time(due_date, weekly, alert_at, now)
        if notify_at is None:
            return "이미 지난 시각", None, ""
        key = alert_key(args["text"], due_date)
        if store.has_pending_question(key, now, ApprovalKind.SCHEDULE_ALERT):
            return "이미 답을 기다리는 알림", None, ""
        if store.has_scheduled_alert(key):
            return "이미 등록된 알림", None, ""
        line = f"알림 {notify_at:%m/%d}({WEEKDAYS[notify_at.weekday()]}) {notify_at:%H:%M}" + (" · 매주" if weekly else "")
        return None, ApprovalRequest.for_alert(args["text"], due_date, notify_at, now), \
            "\n".join([args["message"], line])

    def _departure_approval(self, args, state, now: datetime) -> tuple[str | None, ApprovalRequest | None, str]:
        place_name = args["place_name"]
        judgement = Judgement(action=Action.RECOMMEND, reason="", message=args["message"], place=place_name,
                              arrival_at=args["arrival"], evidence=args.get("evidence") or [])
        log = ToolLog.from_messages(state["messages"])
        reviewed, corrections = review_judgement(judgement, _context(judgement, now, self._deps, log))
        if reviewed.action != Action.RECOMMEND:
            return corrections[0].detail, None, ""
        departure_at = parse_arrival(args["departure_at"])
        if departure_at < now:
            return "출발 시각이 이미 지났습니다", None, ""
        arrival = parse_arrival(args["arrival"])
        self._deps.store.record_recommendation(
            SentRecommendation(weekend_of(arrival.date()), normalize_place_name(place_name), arrival.time()))
        message = "\n".join([reviewed.message, *departure_lines(place_name, departure_at, arrival, log)])
        return None, ApprovalRequest.for_departure(place_name, departure_at, now), message

    def _candidate_approval(self, args, now: datetime,
                            messages: list) -> tuple[str | None, ApprovalRequest | None, str]:
        store = self._deps.store
        place_name = args["place_name"]
        candidate = store.get_candidate(place_name)
        if candidate is not None and candidate.status == CandidateStatus.NEVER:
            return "다시 보지 않기로 한 장소", None, ""
        if store.has_pending_question(place_name, now):
            return "이미 답을 기다리는 장소", None, ""
        if candidate is not None and candidate.status == CandidateStatus.ADDED:
            return "이미 후보인 장소", None, ""
        if candidate is not None and not candidate.is_askable(now):
            return "지금은 묻지 않는 장소", None, ""
        store.propose(place_name, _proposer(place_name, messages))
        return None, ApprovalRequest.for_candidate(place_name, now, store.get_schedule()), args["message"]


def _proposer(place_name: str, messages: list) -> str:
    key = normalize_place_name(place_name)
    said = any(key in normalize_place_name(str(it.content)) for it in messages if isinstance(it, HumanMessage))
    return "부모" if said else "비서"


def departure_lines(place_name: str, departure_at: datetime, arrival: datetime, log: ToolLog) -> list[str]:
    lines = [f"출발 {departure_at:%m/%d}({WEEKDAYS[departure_at.weekday()]}) {departure_at:%H:%M} "
             f"→ 도착 {arrival:%H:%M}"]
    weather = _arrival_weather(log.weather, arrival)
    if weather is not None:
        lines.append(f"날씨 {weather.temperature}℃ · 강수 {weather.precipitation_probability}%"
                     if weather.status == WeatherStatus.FOUND else f"날씨 {weather.status}: {weather.reason}")
    crowd = _place_crowd(log.crowd, place_name)
    if crowd is not None:
        lines.append(f"혼잡도 {crowd.level}" if crowd.level else
                     f"혼잡도 {crowd.status}" + (f": {crowd.reason}" if crowd.reason else ""))
    return lines


def _arrival_weather(results: list[WeatherResult], arrival: datetime) -> WeatherResult | None:
    hour = arrival.replace(minute=0, second=0, microsecond=0)
    matched = [it for it in results if it.hour == hour]
    return (matched or results or [None])[-1]


def _place_crowd(results: list[CrowdResult], place_name: str) -> CrowdResult | None:
    key = normalize_place_name(place_name)
    names = lambda it: {normalize_place_name(it.place_name), normalize_place_name(it.official_name or "")} - {""}
    matched = [it for it in results if any(key in name or name in key for name in names(it))]
    return matched[-1] if matched else None


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}
