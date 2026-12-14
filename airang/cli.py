import argparse
import sqlite3
from datetime import datetime, time
from pathlib import Path

import httpx
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from airang.assistant.agent import NOTICE_EMPTY, WEEKDAYS, build_model, notice_message
from airang.assistant.runner import Assistant, StepResult
from airang.assistant.tools import AssistantDeps, parse_arrival
from airang.chat import alert_line, run_chat
from airang.config import Settings, load_settings
from airang.domain import KST, Answer, Child, DomainError, FamilyProfile, Schedule
from airang.scenario import Scenario, ScenarioError, load_scenario, report, run_scenarios
from airang.store import Store
from airang.tools.blog import blog_lines
from airang.tools.crowd import load_places
from airang.tools.recorder import Recorder

ANSWER_WORDS = {"추가": Answer.ADD, "등록": Answer.REGISTER, "패스": Answer.PASS, "다시보지않기": Answer.NEVER}
ANSWER_LABELS = {it: word for word, it in ANSWER_WORDS.items()}


def main(argv: list[str] | None = None, app: Assistant | None = None) -> int:
    args = _parser().parse_args(argv)
    if app is None and args.command not in ("chat", "scenario"):
        app = build_app(load_settings())
    now = parse_arrival(args.now) if getattr(args, "now", None) else datetime.now(KST)
    try:
        return COMMANDS[args.command](app, args, now)
    except (DomainError, KeyError, ScenarioError) as error:
        print(error)
        return 1

CHECKPOINT_SERDE = JsonPlusSerializer(allowed_msgpack_modules=[
    ("airang.assistant.judgement", "Action"), ("airang.assistant.judgement", "Judgement"),
    ("airang.assistant.judgement", "Evidence")])


def build_app(settings: Settings, callbacks=(), recorder: Recorder | None = None) -> Assistant:
    recorder = recorder or Recorder(settings.mode, httpx.Client())
    deps = AssistantDeps(store=Store(settings.db_path), recorder=recorder, settings=settings,
                         places=tuple(load_places()))
    checkpointer = SqliteSaver(sqlite3.connect(settings.checkpoint_path, check_same_thread=False),
                               serde=CHECKPOINT_SERDE)
    return Assistant(deps, checkpointer,
                     lambda thread_id, step: build_model(settings, settings.mode, settings.llm_dir / thread_id / step),
                     callbacks)


def scenario_app(settings: Settings, scenario: Scenario, work: Path, llm_dir: Path,
                 real: bool) -> tuple[Assistant, Store]:
    local = settings.model_copy(update={
        "mode": "real" if real else "replay", "db_path": work / "airang.db",
        "checkpoint_path": work / "checkpoints.db", "llm_dir": llm_dir, "runs_dir": work / "runs"})
    work.mkdir(parents=True, exist_ok=True)
    # 시나리오의 혼잡도·날씨는 실제 모드에서도 저장 응답이다 (Dec-3)
    recorder = Recorder("replay", httpx.Client(), root=scenario.folder / "api")
    return build_app(local, recorder=recorder), Store(local.db_path)


def _profile(app: Assistant, args, now: datetime) -> int:
    children = tuple(Child(birth_year=int(it[:4]), birth_month=int(it[5:7])) for it in args.child)
    app.save_profile(FamilyProfile(chat_id=0, children=children, region=args.region, has_car=args.car,
                                   preference=args.preference))
    return 0


def _schedule(app: Assistant, args, now: datetime) -> int:
    if args.choice == "ok":
        schedule = Schedule()
    elif args.choice == "off":
        schedule = Schedule(notifications_on=False)
    else:
        search_weekday, search_time = _weekday_time(args.search)
        recommend_weekday, recommend_time = _weekday_time(args.recommend)
        schedule = Schedule(search_weekday=search_weekday, search_time=search_time,
                            recommend_weekday=recommend_weekday, recommend_time=recommend_time)
    app.save_schedule(schedule)
    return 0


def _weekday_time(text: str) -> tuple[int, time]:
    day, clock = text.split()
    return WEEKDAYS.index(day), datetime.strptime(clock, "%H:%M").time()


def _message(app: Assistant, args, now: datetime) -> int:
    _print_step(app.start(args.text, now, app.new_thread_id(now, "message")))
    return 0


def _notice(app: Assistant, args, now: datetime) -> int:
    try:
        text = args.file.read_text(encoding="utf-8")
    except OSError:
        print(f"알림장 파일을 찾지 못했습니다: {args.file}")
        return 1
    if not text.strip():
        print(NOTICE_EMPTY)
        return 1
    _print_step(app.start(notice_message(text), now, app.new_thread_id(now, "notice")))
    return 0


def _run(app: Assistant, args, now: datetime) -> int:
    _print_step(app.scheduled(args.kind, now))
    return 0


def _answer(app: Assistant, args, now: datetime) -> int:
    for it in args.answers:
        approval_id, word = it.split("=")
        _print_step(app.answer(int(approval_id), ANSWER_WORDS[word], now))
    return 0


def _questions(app: Assistant, args, now: datetime) -> int:
    questions = app.open_questions(now)
    if not questions:
        print("없음")
    for it in questions:
        _print_question(it)
    return 0


def _tick(app: Assistant, args, now: datetime) -> int:
    for it in app.due_reminders(now):
        print(f"[출발 알림] {it.place_key} — {it.departure_at:%m-%d %H:%M} 출발")
    for it in app.due_alerts(now):
        print(alert_line(it))
    return 0


def _chat(app: Assistant | None, args, now: datetime) -> int:
    return run_chat(load_settings(), now if args.now else None)


def _scenario(app: Assistant | None, args, now: datetime) -> int:
    if args.record and not args.real:
        print("--record는 --real과 함께 씁니다.")
        return 1
    settings = load_settings()
    real = args.real is not None
    scenarios = [load_scenario(it) for it in args.files]
    work_root = settings.runs_dir / "scenarios" / f"{datetime.now(KST):%Y%m%d-%H%M%S}"
    make_app = lambda scenario, work, llm_dir: scenario_app(settings, scenario, work, llm_dir, real)
    outcomes = run_scenarios(scenarios, make_app, real=real, repeat=args.real or 1, record=args.record,
                             work_root=work_root)
    text = report(outcomes, settings.model, real)
    print(text)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    return 0 if all(it.passed for it in outcomes) else 1


def _print_step(result: StepResult) -> None:
    for it in result.blog_results:
        for line in blog_lines(it):
            print(line)
        print("")
    if result.judgement is not None:
        print(result.judgement.message)
    for it in result.questions:
        _print_question(it)
    if result.stopped_reason:
        print(f"멈춘 이유: {result.stopped_reason}")
    if not result.completed:
        print(f"미완료: {result.incomplete_reason}")
    if result.run_file is not None:
        print(f"실행 기록: {result.run_file}")


def _print_question(question) -> None:
    buttons = "/".join(ANSWER_LABELS[it] for it in Answer if it.fits(question.kind))
    print(f"[질문 {question.approval_id}] {question.place_name} — {question.message} ({buttons})")


COMMANDS = {"profile": _profile, "schedule": _schedule, "message": _message, "notice": _notice, "run": _run, "answer": _answer,
            "questions": _questions, "tick": _tick, "chat": _chat,
            "scenario": _scenario}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="airang")
    commands = parser.add_subparsers(dest="command", required=True)
    profile = commands.add_parser("profile")
    profile.add_argument("--child", action="append", required=True)
    profile.add_argument("--region", required=True)
    profile.add_argument("--car", action="store_true")
    profile.add_argument("--preference")
    schedule = commands.add_parser("schedule")
    schedule.add_argument("choice", choices=["ok", "change", "off"])
    schedule.add_argument("--search")
    schedule.add_argument("--recommend")
    message = commands.add_parser("message")
    message.add_argument("text")
    message.add_argument("--now")
    notice = commands.add_parser("notice")
    notice.add_argument("file", type=Path)
    notice.add_argument("--now")
    run = commands.add_parser("run")
    run.add_argument("kind", choices=["search", "recommend"])
    run.add_argument("--now")
    answer = commands.add_parser("answer")
    answer.add_argument("answers", nargs="+")
    answer.add_argument("--now")
    questions = commands.add_parser("questions")
    questions.add_argument("--now")
    tick = commands.add_parser("tick")
    tick.add_argument("--now")
    chat = commands.add_parser("chat")
    chat.add_argument("--now")
    scenario = commands.add_parser("scenario")
    scenario.add_argument("files", nargs="+", type=Path)
    scenario.add_argument("--real", type=int)
    scenario.add_argument("--record", action="store_true")
    scenario.add_argument("--report", type=Path)
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
