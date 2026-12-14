from datetime import date, datetime

from langchain_core.tools import BaseTool, tool

from airang.assistant.judgement import Evidence
from airang.assistant.tools import DATE_FORMAT_ERROR, NOT_APPROVED, AssistantDeps, ToolLog
from airang.domain import Alert, ApprovalKind, Reminder, alert_key, normalize_place_name


def approval_tools(deps: AssistantDeps, now: datetime, log: ToolLog) -> list[BaseTool]:
    @tool
    def propose_candidate(place_name: str, source: str, message: str) -> str:
        """장소를 후보에 넣자고 부모에게 묻는다. 부모가 [추가]를 눌러야 추가된다.
        source는 '부모'(부모가 말한 곳) 또는 '비서'(비서가 고른 곳), message는 부모에게 보일 질문 문장이다.
        출처는 코드가 부모 메시지를 보고 다시 정한다."""
        approval = deps.store.find_approved(ApprovalKind.CANDIDATE_ADD, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        candidate = deps.store.get_candidate(place_name)
        candidate.add(approval)
        deps.store.save_candidate(candidate)
        return f"{candidate.name}을 후보에 추가했습니다."

    @tool
    def schedule_departure(place_name: str, arrival: str, departure_at: str, message: str,
                           evidence: list[Evidence]) -> str:
        """장소를 추천하고 출발 알림을 등록하자고 묻는다. 부모가 [등록]을 눌러야 등록된다.
        arrival·departure_at은 'YYYY-MM-DD HH:MM'(서울 시각), message는 부모에게 보일 추천 문장이다."""
        approval = deps.store.find_approved(ApprovalKind.DEPARTURE, normalize_place_name(place_name))
        if approval is None:
            return NOT_APPROVED
        # 같은 승인으로 두 번 등록하지 않는다
        if any(it.place_key == approval.target and it.departure_at == approval.expires_at
               for it in deps.store.list_scheduled_reminders()):
            return f"{place_name} 출발 알림은 이미 등록했습니다."
        deps.store.save_reminder(Reminder.schedule(approval))
        return f"{place_name} 출발 알림을 {approval.expires_at:%m-%d %H:%M}에 등록했습니다."

    @tool
    def schedule_alert(text: str, due_date: str, weekly: bool, message: str, alert_at: str = "") -> str:
        """어린이집·유치원 일정이나 준비물 알림을 등록하자고 묻는다. 부모가 [등록]을 눌러야 등록된다.
        text는 챙길 것(예: 체육복), due_date는 보내는 날 'YYYY-MM-DD', weekly는 매주 반복 여부다.
        alert_at은 부모가 알림 시각을 말했을 때만 'YYYY-MM-DD HH:MM'으로 적는다. 비우면 전날 20:00이다.
        message는 부모에게 보일 질문 문장이다."""
        try:
            day = date.fromisoformat(due_date)
        except ValueError:
            return DATE_FORMAT_ERROR
        approval = deps.store.find_approved(ApprovalKind.SCHEDULE_ALERT, alert_key(text, day))
        if approval is None:
            return NOT_APPROVED
        # 같은 승인으로 두 번 등록하지 않는다
        if deps.store.has_alert_for_approval(approval.id):
            return f"{text} 알림은 이미 등록했습니다."
        alert = Alert.schedule(approval, text, day, weekly)
        deps.store.save_alert(alert)
        return f"{text} 알림을 {alert.notify_at:%m-%d %H:%M}에 등록했습니다." + (" 매주 반복합니다." if weekly else "")

    return [propose_candidate, schedule_departure, schedule_alert]
