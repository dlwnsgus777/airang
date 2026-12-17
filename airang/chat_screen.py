import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from langchain_core.callbacks import BaseCallbackHandler
from prompt_toolkit import Application, PromptSession, print_formatted_text
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.shortcuts import choice, confirm
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth

from airang.app import build_app
from airang.assistant.agent import WEEKDAYS
from airang.assistant.questions import Question
from airang.assistant.runner import Assistant
from airang.chat import CARD_WIDTH, LOG, ChatSession
from airang.config import Settings
from airang.domain import KST, Answer, Child, FamilyProfile

TOOL_LABELS = {
    "get_family_profile": "가족 프로필 확인", "list_memories": "기억 확인", "list_candidates": "후보 확인",
    "check_crowd": "혼잡도 확인", "check_weather": "날씨 확인",
    "propose_candidate": "후보 추가", "schedule_departure": "출발 알림 등록", "save_memory": "기억 저장",
    "mark_weekend_busy": "바쁜 주말 저장", "mark_visited": "다녀온 곳 저장",
    "schedule_alert": "일정 알림 등록", "stop_alert": "일정 알림 멈춤",
    "cancel_departure": "출발 알림 취소",
    "mark_never_again": "다시 보지 않기 저장", "list_crowd_places": "혼잡도 지점 확인",
    "update_profile": "가족 프로필 바꾸기", "update_recommend_time": "추천 시각 바꾸기",
    "read_file": "안내 확인",
}

BUNNY = (
    "        ( )      _   ___ ___    _   _  _  ___",
    "  (\\_/)  |      /_\\ |_ _| _ \\  /_\\ | \\| |/ __|",
    "  (^.^) /      / _ \\ | ||   / / _ \\| .` | (_ |",
    "  c(\")(\")     /_/ \\_\\___|_|_\\/_/ \\_\\_|\\_|\\___|",
)
TAGLINE = "아이랑 — 묻기 전에 먼저 알려 주는 육아 비서"
EXAMPLES = ("서울숲 지금 가면 사람 많을까?", "서울숲 가 보고 싶어", "이번 주말 어디 가면 좋을까?")
CROWD_NOTE = "참고: 혼잡도는 서울 주요 장소 121곳만 볼 수 있어요"
# 이 간격(초)마다 때가 된 알림과 예약 실행이 있는지 본다
CHECK_INTERVAL = 30
COMMANDS_HINT = "/run recommend 토요일 추천 · /questions 열린 질문 · /help 명령 · /quit 종료"
BIRTH_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")
BIRTH_MONTH_ERROR = "생년월은 2022-03처럼 적어 주세요. 아이가 여럿이면 쉼표로 나눠 적어 주세요."
NAME_ERROR = "아이 이름을 적어 주세요. 예: 지우"
REGION_ERROR = "사는 곳을 적어 주세요. 예: 성동구"
SOURCE_LABELS = {"부모": "부모 요청", "비서": "비서 제안"}
WELCOME_STYLE = Style.from_dict({"bunny": "#ff87af", "name": "#5fd787 bold", "hint": "#8a8a8a"})


class ToolProgress(BaseCallbackHandler):
    def __init__(self, show: Callable[[str], None]):
        self._show = show

    def on_tool_start(self, serialized: dict, input_str: str, **kwargs) -> None:
        name = serialized.get("name", "")
        self._show(f"· {TOOL_LABELS.get(name, name)} 중…")


def welcome_lines(profile: FamilyProfile | None, settings: Settings, now: datetime,
                  open_count: int) -> list[tuple[str, str]]:
    status = [TAGLINE, "", _profile_line(profile, now),
              *(["재생 모드(녹화된 응답)"] if settings.mode == "replay" else []),
              f"지금 {now:%Y-%m-%d}({WEEKDAYS[now.weekday()]}) {now:%H:%M} · 열린 질문 {open_count}개"]
    lines = [("class:bunny", it) for it in BUNNY] + [("", "")]
    lines += [("", it) for it in _box(status)] + [("", "")]
    lines += [("", " 이렇게 말해 보세요")] + [("class:hint", f"  · {it}") for it in EXAMPLES]
    lines += [("class:hint", f" {CROWD_NOTE}")]
    return lines + [("", ""), ("class:hint", f" {COMMANDS_HINT}")]


def ask_profile(text: Callable[[str], str], yes_no: Callable[[str], bool],
                show: Callable[[str], None]) -> FamilyProfile:
    while not (children := _children(text("아이가 태어난 해와 달 (여럿이면 쉼표로, 예: 2022-03, 2024-07): "))):
        show(BIRTH_MONTH_ERROR)
    children = tuple(replace(it, name=_child_name(it, text, show)) for it in children)
    while not (region := text("사는 곳 (예: 성동구): ").strip()):
        show(REGION_ERROR)
    has_car = yes_no("차가 있나요?")
    return FamilyProfile(chat_id=0, children=children, region=region, has_car=has_car)


def question_card(question: Question) -> str:
    body = [question.place_name] + [wrapped for it in question.message.split("\n") for wrapped in _wrap(it)]
    title = f"╭─ {question.kind}"
    if question.source is not None:
        title += f" · {SOURCE_LABELS.get(question.source, question.source)}"
    return "\n".join([title, *(f"│ {it}" for it in body), "╰─"])


def run_chat(settings: Settings, now: datetime | None) -> int:
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    LOG.addHandler(logging.FileHandler(settings.runs_dir / "chat-errors.log", encoding="utf-8"))
    LOG.propagate = False
    app = build_app(settings, callbacks=[ToolProgress(_show_hint)])
    start = now or datetime.now(KST)
    session = ChatSession(app, app.new_thread_id(start, "chat"), start, print, _choose, _pick,
                          clock=lambda: datetime.now(KST))
    prompt = PromptSession()
    if app.profile() is None:
        print("처음 오셨네요. 맞춤 추천을 위해 가족 정보를 먼저 알려 주세요.")
        app.save_profile(ask_profile(prompt.prompt, confirm, print))
    for style, text in welcome_lines(app.profile(), settings, start, len(app.open_questions(start))):
        print_formatted_text(FormattedText([(style, text)]), style=WELCOME_STYLE)
    threading.Thread(target=_watch_due, args=(prompt, app, session), daemon=True).start()
    draft = ""
    while True:
        try:
            line = prompt.prompt("> ", default=draft)
        except KeyboardInterrupt:
            draft = ""
            continue
        except EOFError:
            return 0
        draft = ""
        if isinstance(line, _Wake):
            # 깨울 때 지운 입력 줄을 다음 입력부터는 다시 남긴다
            prompt.app.erase_when_done = False
            draft = line.draft
            session.check_due()
            continue
        if not session.handle(line):
            return 0


@dataclass(frozen=True)
class _Wake:
    draft: str


def _watch_due(prompt: PromptSession, app: Assistant, session: ChatSession) -> None:
    # 할 일이 있을 때만 입력창을 닫는다. 실행과 질문 카드는 입력창이 닫힌 뒤 원래 흐름에서 한다
    while True:
        time.sleep(CHECK_INTERVAL)
        running = prompt.app
        if running.is_running and running.loop is not None and app.has_due(session.now):
            running.loop.call_soon_threadsafe(_wake, running)


def _wake(running: Application) -> None:
    if running.is_running:
        running.erase_when_done = True
        running.exit(result=_Wake(running.current_buffer.text))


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


def _child_name(child: Child, text: Callable[[str], str], show: Callable[[str], None]) -> str:
    while not (name := text(f"{child.birth_year}-{child.birth_month:02d}생 아이 이름: ").strip()):
        show(NAME_ERROR)
    return name


def _profile_line(profile: FamilyProfile | None, now: datetime) -> str:
    if profile is None:
        return "프로필 없음 — uv run python -m airang.cli profile로 먼저 저장해 주세요"
    ages = [f"{it.age(now.date()).years}세 {it.age(now.date()).months}개월" for it in profile.children]
    car = "차 있음" if profile.has_car else "차 없음"
    if all(it.name for it in profile.children):
        children = ", ".join(f"{it.name} {age}" for it, age in zip(profile.children, ages, strict=True))
    else:
        children = "아이 " + ", ".join(ages)
    return f"{children} · {profile.region} · {car}"


def _box(lines: list[str]) -> list[str]:
    width = max(get_cwidth(it) for it in lines) + 2
    body = [f"│ {it}{' ' * (width - 1 - get_cwidth(it))}│" for it in lines]
    return [f"╭{'─' * width}╮", *body, f"╰{'─' * width}╯"]
