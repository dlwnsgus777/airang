from collections.abc import Callable
from datetime import datetime

from langchain_core.callbacks import BaseCallbackHandler
from prompt_toolkit import PromptSession
from prompt_toolkit.shortcuts import choice

from airang.assistant.agent import WEEKDAYS
from airang.assistant.runner import Assistant, Question, StepResult
from airang.assistant.tools import TIME_FORMAT_ERROR, parse_arrival
from airang.config import Settings
from airang.domain import KST, Answer, DomainError, QuestionsPendingError
from airang.tools.blog import blog_lines

TOOL_LABELS = {
    "get_family_profile": "가족 프로필 확인", "list_memories": "기억 확인", "list_candidates": "후보 확인",
    "check_crowd": "혼잡도 확인", "check_weather": "날씨 확인", "search_blog_posts": "블로그 검색",
    "propose_candidate": "후보 추가", "schedule_departure": "출발 알림 등록", "save_memory": "기억 저장",
    "mark_weekend_busy": "바쁜 주말 저장", "mark_visited": "다녀온 곳 저장",
}
HELP = "\n".join([
    "/now YYYY-MM-DD HH:MM  지금 시각을 바꾼다",
    "/questions             답을 기다리는 질문에 답한다",
    "/run search|recommend  정기 실행을 돌린다",
    "/tick                  보낼 출발 알림을 확인한다",
    "/help                  명령 목록을 본다",
    "/quit                  대화를 끝낸다",
])


class ToolProgress(BaseCallbackHandler):
    def __init__(self, show: Callable[[str], None]):
        self._show = show

    def on_tool_start(self, serialized: dict, input_str: str, **kwargs) -> None:
        name = serialized.get("name", "")
        self._show(f"· {TOOL_LABELS.get(name, name)} 중…")


class ChatSession:
    def __init__(self, app: Assistant, thread_id: str, now: datetime,
                 show: Callable[[str], None], ask: Callable[[Question, bool], Answer | None]):
        self._app = app
        self._thread_id = thread_id
        self.now = now
        self._show = show
        self._ask = ask

    def handle(self, line: str) -> bool:
        line = line.strip()
        if line == "/quit":
            return False
        if line == "/help":
            self._show(HELP)
        elif line == "/questions":
            self._questions()
        elif line.startswith("/now "):
            self._move_now(line.removeprefix("/now "))
        elif line == "/tick":
            self._tick()
        elif line in ("/run search", "/run recommend"):
            self._step(self._app.scheduled(line.removeprefix("/run "), self.now), later=True)
        elif line.startswith("/"):
            self._show("모르는 명령입니다. /help를 입력해 보세요.")
        elif line:
            self._say(line)
        return True

    def _questions(self) -> None:
        questions = self._app.open_questions(self.now)
        if not questions:
            self._show("답을 기다리는 질문이 없습니다.")
        for it in questions:
            self._answer(it, later=True)

    def _move_now(self, text: str) -> None:
        try:
            self.now = parse_arrival(text)
        except ValueError:
            self._show(TIME_FORMAT_ERROR)
        else:
            self._show(f"지금: {self.now:%Y-%m-%d %H:%M} ({WEEKDAYS[self.now.weekday()]})")

    def _tick(self) -> None:
        reminders = self._app.due_reminders(self.now)
        if not reminders:
            self._show("보낼 출발 알림이 없습니다.")
        for it in reminders:
            self._show(f"[출발 알림] {it.place_key} — {it.departure_at:%m-%d %H:%M} 출발")

    def _say(self, line: str) -> None:
        try:
            self._step(self._app.say(line, self.now, self._thread_id), later=False)
        except QuestionsPendingError as error:
            self._show(str(error))
            for it in self._app.open_questions(self.now, self._thread_id):
                self._answer(it, later=False)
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
        if result.run_file is not None:
            self._show(f"실행 기록: {result.run_file}")
        for it in result.questions:
            self._answer(it, later)

    def _answer(self, question: Question, later: bool) -> None:
        answer = self._ask(question, later)
        if answer is not None:
            self._step(self._app.answer(question.approval_id, answer, self.now), later)


def run_chat(settings: Settings, now: datetime | None) -> int:
    from airang.cli import build_app

    app = build_app(settings, callbacks=[ToolProgress(print)])
    start = now or datetime.now(KST)
    session = ChatSession(app, app.new_thread_id(start, "chat"), start, print, _choose)
    print("아이랑과 대화를 시작합니다. /help로 명령을 볼 수 있습니다.")
    prompt = PromptSession()
    while True:
        try:
            line = prompt.prompt("> ")
        except KeyboardInterrupt:
            continue
        except EOFError:
            return 0
        if not session.handle(line):
            return 0


def _choose(question: Question, later: bool) -> Answer | None:
    options = [(it, f"[{it.value}]") for it in Answer if it.fits(question.kind)]
    if later:
        options.append((None, "[나중에]"))
    while True:
        try:
            return choice(f"[질문 {question.approval_id}] {question.place_name} — {question.message}",
                          options=options)
        except KeyboardInterrupt:
            if later:
                return None
