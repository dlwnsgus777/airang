import logging
import re
from collections.abc import Callable
from datetime import datetime

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import ModelError, ModelRateLimitError
from prompt_toolkit import Application, PromptSession, print_formatted_text
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.shortcuts import choice, confirm
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth

from airang.assistant.agent import NOTICE_EMPTY, WEEKDAYS, notice_message
from airang.assistant.runner import Assistant, Question, StepResult
from airang.assistant.tools import TIME_FORMAT_ERROR, parse_arrival
from airang.config import Settings
from airang.domain import (KST, Alert, Answer, ApprovalKind, Child, DomainError, FamilyProfile, QuestionsPendingError,
                           normalize_place_name)
from airang.tools.blog import blog_lines

TOOL_LABELS = {
    "get_family_profile": "가족 프로필 확인", "list_memories": "기억 확인", "list_candidates": "후보 확인",
    "check_crowd": "혼잡도 확인", "check_weather": "날씨 확인", "search_blog_posts": "블로그 검색",
    "propose_candidate": "후보 추가", "schedule_departure": "출발 알림 등록", "save_memory": "기억 저장",
    "mark_weekend_busy": "바쁜 주말 저장", "mark_visited": "다녀온 곳 저장",
    "schedule_alert": "일정 알림 등록", "stop_alert": "일정 알림 멈춤",
    "mark_never_again": "다시 보지 않기 저장", "list_crowd_places": "혼잡도 지점 확인",
    "update_profile": "가족 프로필 바꾸기",
}
# 같은 종류 질문이 둘 이상이면 목록으로 묻는다: (종류, 여러 곳 고르기, 고른 곳의 답)
LIST_KINDS = ((ApprovalKind.CANDIDATE_ADD, True, Answer.ADD), (ApprovalKind.DEPARTURE, False, Answer.REGISTER))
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

BUNNY = (
    "        ( )      _   ___ ___    _   _  _  ___",
    "  (\\_/)  |      /_\\ |_ _| _ \\  /_\\ | \\| |/ __|",
    "  (^.^) /      / _ \\ | ||   / / _ \\| .` | (_ |",
    "  c(\")(\")     /_/ \\_\\___|_|_\\/_/ \\_\\_|\\_|\\___|",
)
TAGLINE = "아이랑 — 묻기 전에 먼저 알려 주는 육아 비서"
EXAMPLES = ("수원에 아이랑 갈만한 곳 찾아줘", "서울숲 가 보고 싶어", "이번 주말 어디 가면 좋을까?")
COMMANDS_HINT = "/run search 수요일 탐색 · /questions 열린 질문 · /help 명령 · /quit 종료"
BIRTH_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")
BIRTH_MONTH_ERROR = "생년월은 2022-03처럼 적어 주세요. 아이가 여럿이면 쉼표로 나눠 적어 주세요."
REGION_ERROR = "사는 곳을 적어 주세요. 예: 성동구"
LOG = logging.getLogger(__name__)
CARD_WIDTH = 42
SOURCE_LABELS = {"부모": "부모 요청", "비서": "비서 제안"}
RATE_LIMIT_MESSAGE = "오늘 모델 사용 한도를 다 썼습니다. 한도가 풀린 뒤 다시 말해 주세요."
WELCOME_STYLE = Style.from_dict({"bunny": "#ff87af", "name": "#5fd787 bold", "hint": "#8a8a8a"})


class ToolProgress(BaseCallbackHandler):
    def __init__(self, show: Callable[[str], None]):
        self._show = show

    def on_tool_start(self, serialized: dict, input_str: str, **kwargs) -> None:
        name = serialized.get("name", "")
        self._show(f"· {TOOL_LABELS.get(name, name)} 중…")


class ChatSession:
    def __init__(self, app: Assistant, thread_id: str, now: datetime,
                 show: Callable[[str], None], ask: Callable[[Question, bool], Answer | None],
                 pick: Callable[[list[Question], bool, bool], list[Question] | None]):
        self._app = app
        self._thread_id = thread_id
        self.now = now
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
            self._show(f"비서를 부르지 못했습니다: {_summary(error)}")
        except Exception as error:
            LOG.exception("대화 처리 실패: %s", line)
            self._show(f"처리하지 못했습니다: {_summary(error)}")
        return True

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
        reminders = self._app.due_reminders(self.now)
        alerts = self._app.due_alerts(self.now)
        if not reminders and not alerts:
            self._show("보낼 알림이 없습니다.")
        for it in reminders:
            self._show(f"[출발 알림] {it.place_key} — {it.departure_at:%m-%d %H:%M} 출발")
        for it in alerts:
            self._show(alert_line(it))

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
        rest = list(questions)
        for kind, many, yes in LIST_KINDS:
            same = [it for it in questions if it.kind == kind]
            if len(same) < 2:
                continue
            rest = [it for it in rest if it.kind != kind]
            chosen = self._pick(same, many, later)
            if chosen is None:
                continue
            for it in same:
                answer = yes if it in chosen else Answer.PASS
                self._step(self._app.answer(it.approval_id, answer, self.now), later)
        for it in rest:
            self._answer(it, later)

    def _answer(self, question: Question, later: bool) -> None:
        answer = self._ask(question, later)
        if answer is not None:
            self._step(self._app.answer(question.approval_id, answer, self.now), later)


def welcome_lines(profile: FamilyProfile | None, settings: Settings, now: datetime,
                  open_count: int) -> list[tuple[str, str]]:
    status = [TAGLINE, "", _profile_line(profile, now),
              *(["재생 모드(녹화된 응답)"] if settings.mode == "replay" else []),
              f"지금 {now:%Y-%m-%d}({WEEKDAYS[now.weekday()]}) {now:%H:%M} · 열린 질문 {open_count}개"]
    lines = [("class:bunny", it) for it in BUNNY] + [("", "")]
    lines += [("", it) for it in _box(status)] + [("", "")]
    lines += [("", " 이렇게 말해 보세요")] + [("class:hint", f"  · {it}") for it in EXAMPLES]
    return lines + [("", ""), ("class:hint", f" {COMMANDS_HINT}")]


def ask_profile(text: Callable[[str], str], yes_no: Callable[[str], bool],
                show: Callable[[str], None]) -> FamilyProfile:
    while not (children := _children(text("아이가 태어난 해와 달 (여럿이면 쉼표로, 예: 2022-03, 2024-07): "))):
        show(BIRTH_MONTH_ERROR)
    while not (region := text("사는 곳 (예: 성동구): ").strip()):
        show(REGION_ERROR)
    has_car = yes_no("차가 있나요?")
    return FamilyProfile(chat_id=0, children=children, region=region, has_car=has_car)


def alert_line(alert: Alert) -> str:
    return f"[일정 알림] {alert.text} — {alert.notify_at:%m-%d %H:%M}" + (" (매주)" if alert.weekly else "")


def question_card(question: Question) -> str:
    body = [question.place_name] + [wrapped for it in question.message.split("\n") for wrapped in _wrap(it)]
    title = f"╭─ {question.kind}"
    if question.source is not None:
        title += f" · {SOURCE_LABELS.get(question.source, question.source)}"
    return "\n".join([title, *(f"│ {it}" for it in body), "╰─"])


def run_chat(settings: Settings, now: datetime | None) -> int:
    from airang.cli import build_app

    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    LOG.addHandler(logging.FileHandler(settings.runs_dir / "chat-errors.log", encoding="utf-8"))
    LOG.propagate = False
    app = build_app(settings, callbacks=[ToolProgress(_show_hint)])
    start = now or datetime.now(KST)
    session = ChatSession(app, app.new_thread_id(start, "chat"), start, print, _choose, _pick)
    prompt = PromptSession()
    if app.profile() is None:
        print("처음 오셨네요. 맞춤 추천을 위해 가족 정보를 먼저 알려 주세요.")
        app.save_profile(ask_profile(prompt.prompt, confirm, print))
    for style, text in welcome_lines(app.profile(), settings, start, len(app.open_questions(start))):
        print_formatted_text(FormattedText([(style, text)]), style=WELCOME_STYLE)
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
            return choice(question_card(question), options=options)
        except KeyboardInterrupt:
            if later:
                return None


def _pick(questions: list[Question], many: bool, later: bool) -> list[Question] | None:
    for it in questions:
        print(question_card(it))
    if not many:
        options = [(index, it.place_name) for index, it in enumerate(questions)] + [(-1, "[고르지 않음]")]
        if later:
            options.append((None, "[나중에]"))
        while True:
            try:
                index = choice("한 곳을 고르세요. 나머지는 [이번엔 패스]입니다.", options=options)
            except KeyboardInterrupt:
                if later:
                    return None
                continue
            if index is None:
                return None
            return [] if index < 0 else [questions[index]]
    return _check_list(questions, later)


def _check_list(questions: list[Question], later: bool) -> list[Question] | None:
    state = {"at": 0, "checked": set()}
    bindings = KeyBindings()

    @bindings.add("up")
    def _(event):
        state["at"] = max(0, state["at"] - 1)

    @bindings.add("down")
    def _(event):
        state["at"] = min(len(questions) - 1, state["at"] + 1)

    @bindings.add("space")
    def _(event):
        state["checked"] ^= {state["at"]}

    @bindings.add("enter")
    def _(event):
        event.app.exit(result=[it for index, it in enumerate(questions) if index in state["checked"]])

    @bindings.add("c-c")
    def _(event):
        if later:
            event.app.exit(result=None)

    def lines():
        guide = "스페이스로 고르고 Enter로 확정합니다. 고르지 않은 곳은 [이번엔 패스]입니다."
        rows = [("", guide + (" Ctrl+C는 [나중에]입니다." if later else "") + "\n")]
        for index, it in enumerate(questions):
            mark = "[x]" if index in state["checked"] else "[ ]"
            rows.append(("reverse" if index == state["at"] else "", f"{mark} {it.place_name}\n"))
        return rows

    layout = Layout(Window(FormattedTextControl(lines), height=len(questions) + 1))
    return Application(layout=layout, key_bindings=bindings, full_screen=False).run()


def _summary(error: Exception) -> str:
    first = (str(error).splitlines() or [type(error).__name__])[0]
    return first.split(" {", 1)[0].strip()


def _show_hint(text: str) -> None:
    print_formatted_text(FormattedText([("class:hint", text)]), style=WELCOME_STYLE)


def _wrap(text: str) -> list[str]:
    lines = [""]
    for word in text.split(" "):
        joined = f"{lines[-1]} {word}" if lines[-1] else word
        if lines[-1] and get_cwidth(joined) > CARD_WIDTH:
            lines.append(word)
        else:
            lines[-1] = joined
    return lines


def _children(text: str) -> tuple[Child, ...]:
    births = [BIRTH_MONTH.fullmatch(it.strip()) for it in text.split(",")]
    if not all(births):
        return ()
    return tuple(Child(int(it[1]), int(it[2])) for it in births)


def _profile_line(profile: FamilyProfile | None, now: datetime) -> str:
    if profile is None:
        return "프로필 없음 — uv run python -m airang.cli profile로 먼저 저장해 주세요"
    ages = ", ".join(f"{it.age(now.date()).years}세 {it.age(now.date()).months}개월" for it in profile.children)
    car = "차 있음" if profile.has_car else "차 없음"
    return f"아이 {ages} · {profile.region} · {car}"


def _box(lines: list[str]) -> list[str]:
    width = max(get_cwidth(it) for it in lines) + 2
    body = [f"│ {it}{' ' * (width - 1 - get_cwidth(it))}│" for it in lines]
    return [f"╭{'─' * width}╮", *body, f"╰{'─' * width}╯"]
