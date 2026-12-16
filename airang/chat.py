import logging
from collections.abc import Callable
from datetime import datetime

from langchain_core.exceptions import ModelError, ModelRateLimitError
from prompt_toolkit.utils import get_cwidth

from airang.assistant.agent import NOTICE_EMPTY, WEEKDAYS, notice_message
from airang.assistant.questions import Question, group_questions
from airang.assistant.runner import Assistant, StepResult
from airang.domain import (
    TIME_FORMAT_ERROR,
    Alert,
    Answer,
    DomainError,
    QuestionsPendingError,
    Reminder,
    normalize_place_name,
    parse_arrival,
)
from airang.tools.blog import blog_lines
from airang.tools.crowd import CrowdResult, CrowdStatus

PENDING_GUIDE = "먼저 답을 기다리는 질문에 답해 주세요."
NOTICE_GUIDE = "알림장을 붙여 넣고 빈 줄에서 Enter를 누르세요."
HELP = "\n".join([
    "/now YYYY-MM-DD HH:MM  지금 시각을 바꾼다",
    "/questions             답을 기다리는 질문에 답한다",
    "/run search|recommend  정기 실행을 돌린다",
    "/tick                  보낼 출발 알림을 확인한다",
    "/알림장                알림장을 붙여 넣어 준비물과 일정 알림을 받는다",
    "/지점 [단어]           혼잡도를 볼 수 있는 곳을 본다",
    "/help                  명령 목록을 본다",
    "/quit                  대화를 끝낸다",
])
LOG = logging.getLogger(__name__)
CARD_WIDTH = 42
CROWD_SENTENCES = {"여유": "한산해요", "보통": "사람이 적당해요", "약간 붐빔": "사람이 조금 많아요", "붐빔": "사람이 많아요"}
NO_LEVEL = (CrowdStatus.NOT_COVERED, CrowdStatus.UNAVAILABLE)
RATE_LIMIT_MESSAGE = "오늘 모델 사용 한도를 다 썼습니다. 한도가 풀린 뒤 다시 말해 주세요."


class ChatSession:
    def __init__(self, app: Assistant, thread_id: str, now: datetime,
                 show: Callable[[str], None], ask: Callable[[Question, bool], Answer | None],
                 pick: Callable[[list[Question], bool, bool], list[Question] | None],
                 clock: Callable[[], datetime] | None = None):
        self._app = app
        self._thread_id = thread_id
        # 시계를 받으면 "지금"이 실제 시간처럼 흐른다. 안 받으면 /now로만 바뀐다
        self._clock = clock
        self._fixed_now = now
        self._offset = now - clock() if clock else None
        self._show = show
        self._ask = ask
        self._pick = pick
        self._notice: list[str] | None = None

    def handle(self, line: str) -> bool:
        line = line.strip()
        if line == "/quit":
            return False
        try:
            if self._notice is not None:
                self._collect(line)
            elif line == "/help":
                self._show(HELP)
            elif line == "/알림장":
                self._notice = []
                self._show(NOTICE_GUIDE)
            elif line == "/questions":
                self._questions()
            elif line.startswith("/now "):
                self._move_now(line.removeprefix("/now "))
            elif line == "/지점" or line.startswith("/지점 "):
                self._places(line.removeprefix("/지점").strip())
            elif line == "/tick":
                self._tick()
            elif line in ("/run search", "/run recommend"):
                self._step(self._app.scheduled(line.removeprefix("/run "), self.now), later=True)
            elif line.startswith("/"):
                self._show("모르는 명령입니다. /help를 입력해 보세요.")
            elif line:
                self._say(line)
        except ModelRateLimitError:
            self._show(RATE_LIMIT_MESSAGE)
        except ModelError as error:
            LOG.exception("모델 호출 실패: %s", line)
            self._show(f"비서를 부르지 못했습니다: {error_summary(error)}")
        except Exception as error:
            LOG.exception("대화 처리 실패: %s", line)
            self._show(f"처리하지 못했습니다: {error_summary(error)}")
        return True

    @property
    def now(self) -> datetime:
        return self._clock() + self._offset if self._clock else self._fixed_now

    @now.setter
    def now(self, value: datetime) -> None:
        if self._clock:
            self._offset = value - self._clock()
        else:
            self._fixed_now = value

    def check_due(self) -> None:
        """chat이 켜져 있는 동안 때가 된 알림과 돌 차례인 예약 실행을 명령 없이 처리한다."""
        try:
            self._show_due_alerts()
            for kind in self._app.due_runs(self.now):
                self._step(self._app.scheduled(kind, self.now), later=True)
        except ModelRateLimitError:
            self._show(RATE_LIMIT_MESSAGE)
        except ModelError as error:
            LOG.exception("예약 실행 중 모델 호출 실패")
            self._show(f"비서를 부르지 못했습니다: {error_summary(error)}")
        except Exception as error:
            LOG.exception("예약 실행 실패")
            self._show(f"처리하지 못했습니다: {error_summary(error)}")

    def _collect(self, line: str) -> None:
        if line:
            self._notice.append(line)
            return
        text = "\n".join(self._notice)
        self._notice = None
        if not text:
            self._show(NOTICE_EMPTY)
            return
        self._say(notice_message(text))

    def _questions(self) -> None:
        questions = self._app.open_questions(self.now)
        if not questions:
            self._show("답을 기다리는 질문이 없습니다.")
        self._answer_all(questions, later=True)

    def _places(self, word: str) -> None:
        key = normalize_place_name(word)
        names = [it.name for it in self._app.crowd_places() if key in normalize_place_name(it.name)]
        if not names:
            self._show(f'"{word}"이 든 지점이 없습니다. /지점으로 전체 목록을 보세요.')
            return
        self._show(f"혼잡도를 볼 수 있는 곳 {len(names)}곳")
        lines = [names[0]]
        for name in names[1:]:
            joined = f"{lines[-1]}, {name}"
            # 다음 줄로 넘길 때 붙는 쉼표까지 한 줄 너비에 넣는다
            if get_cwidth(joined) + 1 > CARD_WIDTH:
                lines[-1] += ","
                lines.append(name)
            else:
                lines[-1] = joined
        for it in lines:
            self._show(it)

    def _move_now(self, text: str) -> None:
        try:
            self.now = parse_arrival(text)
        except ValueError:
            self._show(TIME_FORMAT_ERROR)
        else:
            self._show(f"지금: {self.now:%Y-%m-%d %H:%M} ({WEEKDAYS[self.now.weekday()]})")

    def _tick(self) -> None:
        if not self._show_due_alerts():
            self._show("보낼 알림이 없습니다.")

    def _show_due_alerts(self) -> bool:
        reminders = self._app.due_reminders(self.now)
        alerts = self._app.due_alerts(self.now)
        for it in reminders:
            for line in departure_alert_lines(it, self._app.crowd_now(it.place_key, self.now)):
                self._show(line)
        for it in alerts:
            for line in schedule_alert_lines(it):
                self._show(line)
        return bool(reminders or alerts)

    def _say(self, line: str) -> None:
        try:
            self._step(self._app.say(line, self.now, self._thread_id), later=False)
        except QuestionsPendingError:
            self._show(PENDING_GUIDE)
            self._answer_all(self._app.open_questions(self.now, self._thread_id), later=False)
        except DomainError as error:
            self._show(str(error))

    def _step(self, result: StepResult, later: bool) -> None:
        for it in result.blog_results:
            for line in blog_lines(it):
                self._show(line)
            self._show("")
        if result.judgement is not None:
            self._show(result.judgement.message)
        if result.stopped_reason:
            self._show(f"멈춘 이유: {result.stopped_reason}")
        if not result.completed:
            self._show(f"미완료: {result.incomplete_reason}")
        self._answer_all(list(result.questions), later)

    def _answer_all(self, questions: list[Question], later: bool) -> None:
        lists, rest = group_questions(questions)
        for group in lists:
            chosen = self._pick(list(group.questions), group.many, later)
            if chosen is None:
                continue
            for question, answer in group.answers(chosen):
                self._send_answer(question, answer, later)
        for it in rest:
            self._answer(it, later)

    def _answer(self, question: Question, later: bool) -> None:
        answer = self._ask(question, later)
        if answer is not None:
            self._send_answer(question, answer, later)

    def _send_answer(self, question: Question, answer: Answer, later: bool) -> None:
        try:
            result = self._app.answer(question.approval_id, answer, self.now)
        except DomainError as error:
            self._show(str(error))
            return
        self._step(result, later)


def departure_alert_lines(reminder: Reminder, crowd: CrowdResult) -> list[str]:
    place = reminder.place_key
    sentence = CROWD_SENTENCES.get(crowd.level) if crowd.status not in NO_LEVEL else None
    now_line = f"지금 {place}{_topic(place)} {sentence}." if sentence else "지금 사람이 얼마나 있는지는 확인하지 못했어요."
    return ["[출발 알림]", f"오늘은 {place}에 가는 날이에요. {reminder.departure_at:%H:%M}에 출발하세요.", now_line]


def schedule_alert_lines(alert: Alert) -> list[str]:
    day = f"{alert.due_date:%m/%d} {WEEKDAYS[alert.due_date.weekday()]}"
    gap = (alert.due_date - alert.notify_at.date()).days
    when = {0: f"오늘({day})", 1: f"내일({day})"}.get(gap, f"{alert.due_date:%m/%d}({WEEKDAYS[alert.due_date.weekday()]})")
    lines = ["[일정 알림]", f"{when} {alert.text} 잊지 마세요."]
    if alert.weekly:
        lines.append(f"매주 {WEEKDAYS[alert.due_date.weekday()]}요일 일정이라 매주 알려 드려요.")
    return lines


def alert_line(alert: Alert) -> str:
    return f"[일정 알림] {alert.text} — {alert.notify_at:%m-%d %H:%M}" + (" (매주)" if alert.weekly else "")


def error_summary(error: Exception) -> str:
    first = (str(error).splitlines() or [type(error).__name__])[0]
    return first.split(" {", 1)[0].strip()


def _topic(word: str) -> str:
    # 마지막 글자에 받침이 있으면 "은", 없으면 "는"
    last = ord(word[-1]) - 0xAC00
    return "은" if 0 <= last < 11172 and last % 28 else "는"
