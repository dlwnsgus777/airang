from dataclasses import replace
from datetime import date, datetime, time

from langchain_core.tools import BaseTool, tool

from airang.assistant.tools import DATE_FORMAT_ERROR, PROFILE_CHANGED, AssistantDeps, ToolLog
from airang.domain import KST, VISIT_BLOCK, Answer, normalize_place_name, weekend_of


def record_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    @tool
    def stop_alert(text: str) -> str:
        """부모가 그만 챙겨도 된다고 한 일정 알림을 멈춘다. 승인 없이 바로 멈춘다."""
        key = normalize_place_name(text)
        matched = [it for it in deps.store.list_scheduled_alerts()
                   if key in normalize_place_name(it.text) or normalize_place_name(it.text) in key]
        if not matched:
            return "등록된 알림 중 맞는 것이 없습니다."
        # 둘 이상이면 다른 알림을 잘못 멈출 수 있어 고르지 않는다
        if len(matched) > 1:
            return "어느 알림인지 부모에게 물어보세요: " + ", ".join(it.text for it in matched)
        alert = matched[0]
        alert.stop()
        deps.store.save_alert(alert)
        return f"{alert.text} 알림을 멈췄습니다."

    @tool
    def save_memory(text: str) -> str:
        """부모가 말한 조건이나 취향을 한 문장으로 기억에 남긴다."""
        deps.store.add_memory(text, now)
        return "기억했습니다."

    @tool
    def mark_weekend_busy(day: str) -> str:
        """부모가 그 주말에 다른 일정이 있다고 하면 그 날짜 'YYYY-MM-DD'를 남긴다."""
        try:
            weekend = weekend_of(date.fromisoformat(day))
        except ValueError:
            return DATE_FORMAT_ERROR
        deps.store.mark_weekend_busy(weekend)
        return f"{weekend} 주말은 추천하지 않습니다."

    @tool
    def mark_visited(place_name: str, day: str) -> str:
        """부모가 다녀왔다고 한 장소와 날짜 'YYYY-MM-DD'를 남긴다. 30일 동안 추천하지 않는다."""
        try:
            at = datetime.combine(date.fromisoformat(day), time(0, 0), KST)
        except ValueError:
            return DATE_FORMAT_ERROR
        candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
        candidate.mark_visited(at)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}은 {at + VISIT_BLOCK:%Y-%m-%d}까지 추천하지 않습니다."

    @tool
    def mark_never_again(place_name: str) -> str:
        """부모가 다시 보지 않겠다고 한 장소를 남긴다. 그 장소는 다시 묻거나 추천하지 않는다. 승인 없이 바로 남긴다."""
        candidate = deps.store.get_candidate(place_name) or deps.store.propose(place_name, "부모")
        candidate.never_again()
        deps.store.save_candidate(candidate)
        deps.store.add_memory(f"{candidate.name}은 {Answer.NEVER}", now)
        return f"{candidate.name}은 다시 묻거나 추천하지 않습니다."

    @tool
    def update_profile(region: str = "", has_car: bool | None = None, preference: str = "") -> str:
        """부모가 이사했거나 차가 생기거나 없어졌거나 선호가 바뀌었다고 하면 가족 프로필을 바꾼다.
        승인 없이 바로 바꾼다. 바꿀 항목만 넘긴다."""
        profile = deps.store.get_profile()
        if profile is None:
            return "프로필 없음"
        changes = {}
        if region.strip():
            changes["region"] = region.strip()
        if has_car is not None:
            changes["has_car"] = has_car
        if preference.strip():
            changes["preference"] = preference.strip()
        if not changes:
            return "바꿀 항목이 없습니다."
        deps.store.save_profile(replace(profile, **changes))
        return " ".join(PROFILE_CHANGED[key](value) for key, value in changes.items())

    return [stop_alert, save_memory, mark_weekend_busy, mark_visited, mark_never_again, update_profile]
