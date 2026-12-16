import re
from datetime import date, datetime

from langchain_core.messages import HumanMessage

from airang.assistant.agent import WEEKDAYS, review_context
from airang.assistant.judgement import Action, Judgement, review_judgement
from airang.assistant.questions import Question
from airang.assistant.tools import AssistantDeps, ToolLog
from airang.domain import (
    ApprovalKind,
    ApprovalRequest,
    CandidateStatus,
    SentRecommendation,
    alert_key,
    alert_time,
    normalize_place_name,
    parse_arrival,
    weekend_of,
)
from airang.store import PausedCall
from airang.tools.crowd import CrowdResult
from airang.tools.weather import WeatherResult, WeatherStatus

SEARCH_NO_CANDIDATE = "정기 탐색에서는 후보를 묻지 않음"


class ApprovalChecker:
    def __init__(self, deps: AssistantDeps):
        self._deps = deps

    def check(self, interrupt, state, now: datetime, thread_id: str,
              ask_candidates: bool) -> tuple[str | None, Question | None]:
        args = interrupt.value["args"]
        name = interrupt.value["name"]
        if name == "schedule_alert":
            place_name = args["text"]
            reason, approval, message = self._alert(args, now)
        elif name == "schedule_departure":
            place_name = args["place_name"]
            reason, approval, message = self._departure(args, state, now)
        elif not ask_candidates:
            return SEARCH_NO_CANDIDATE, None
        else:
            place_name = args["place_name"]
            reason, approval, message = self._candidate(args, now, state["messages"])
        if reason is not None:
            return reason, None
        store = self._deps.store
        store.save_approval(approval)
        store.save_paused_call(PausedCall(approval.id, thread_id, interrupt.id, place_name, message))
        return None, Question(approval.id, approval.kind, place_name, message, self.source(approval))

    def source(self, approval: ApprovalRequest) -> str | None:
        if approval.kind != ApprovalKind.CANDIDATE_ADD:
            return None
        candidate = self._deps.store.get_candidate(approval.target)
        return candidate.source if candidate is not None else None

    def _alert(self, args, now: datetime) -> tuple[str | None, ApprovalRequest | None, str]:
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
        profile = store.get_profile()
        names = [it.name for it in profile.children if it.name] if profile else []
        # 아이 이름이 저장돼 있으면 누구 것인지 알 수 있게 항목 앞에 이름이 있어야 한다
        if names and not any(args["text"].strip().startswith(it) for it in names):
            return f"아이 이름 없음: text 앞에 아이 이름을 붙인다({', '.join(names)})", None, ""
        key = alert_key(args["text"], due_date)
        if store.has_pending_question(key, now, ApprovalKind.SCHEDULE_ALERT):
            return "이미 답을 기다리는 알림", None, ""
        if store.has_scheduled_alert(key):
            return "이미 등록된 알림", None, ""
        line = f"알림 {notify_at:%m/%d}({WEEKDAYS[notify_at.weekday()]}) {notify_at:%H:%M}" + (" · 매주" if weekly else "")
        return None, ApprovalRequest.for_alert(args["text"], due_date, notify_at, now), \
            "\n".join([args["message"], line])

    def _departure(self, args, state, now: datetime) -> tuple[str | None, ApprovalRequest | None, str]:
        place_name = args["place_name"]
        try:
            departure_at = parse_arrival(args["departure_at"])
            arrival = parse_arrival(args["arrival"])
        except ValueError:
            return "날짜·시각 형식 오류", None, ""
        judgement = Judgement(action=Action.RECOMMEND, reason="", message=args["message"], place=place_name,
                              arrival_at=args["arrival"], evidence=args.get("evidence") or [])
        log = ToolLog.from_messages(state["messages"])
        reviewed, corrections = review_judgement(judgement, review_context(judgement, now, self._deps, log))
        if reviewed.action != Action.RECOMMEND:
            return corrections[0].detail, None, ""
        if departure_at < now:
            return "출발 시각이 이미 지났습니다", None, ""
        self._deps.store.record_recommendation(
            SentRecommendation(weekend_of(arrival.date()), normalize_place_name(place_name), arrival.time()))
        # 등록할지는 카드 버튼이 묻는다. 모델이 추천 문장에 같은 질문을 넣으면 그 문장을 뺀다
        sentences = re.split(r"(?<=[.!?])\s+", reviewed.message.strip())
        recommendation = " ".join(it for it in sentences if not (it.endswith("?") and ("등록" in it or "알림" in it)))
        message = "\n".join([recommendation, *departure_lines(place_name, departure_at, arrival, log)])
        return None, ApprovalRequest.for_departure(place_name, departure_at, now), message

    def _candidate(self, args, now: datetime, messages: list) -> tuple[str | None, ApprovalRequest | None, str]:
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
    def names(it):
        return {normalize_place_name(it.place_name), normalize_place_name(it.official_name or "")} - {""}

    matched = [it for it in results if any(key in name or name in key for name in names(it))]
    return matched[-1] if matched else None
