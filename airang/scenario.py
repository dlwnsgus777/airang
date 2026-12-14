import shutil
import tomllib
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from airang.assistant.runner import Assistant, StepResult
from airang.assistant.tools import parse_arrival
from langchain_core.messages import AIMessage

from airang.assistant.judgement import Action
from airang.domain import Answer, ApprovalKind, ApprovalRequest, Child, FamilyProfile, normalize_place_name
from airang.store import Store

INPUT_KINDS = ("message", "run", "answer", "tick")
MODEL_PRICES = {"gpt-6-luna": (0.10, 0.50)}  # 100만 토큰당 달러 (입력, 출력)


class ScenarioError(ValueError):
    """시나리오 파일이 형식에 맞지 않거나 단계를 실행할 수 없을 때 난다."""


@dataclass(frozen=True)
class Step:
    now: datetime
    kind: str
    value: str
    place: str | None = None
    expect: tuple[str, ...] = ()
    avoid: tuple[str, ...] = ()
    called: tuple[str, ...] = ()
    not_called: tuple[str, ...] = ()
    candidates: tuple[str, ...] | None = None
    notified: tuple[str, ...] = ()
    rest: str | None = None


@dataclass(frozen=True)
class Scenario:
    name: str
    folder: Path
    profiles: dict[str, FamilyProfile]
    candidates: tuple[str, ...]
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class StepOutcome:
    labels: frozenset[str]
    places: tuple[str, ...]
    failures: tuple[str, ...]
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class RunOutcome:
    scenario: str
    profile: str
    round: int
    steps: tuple[StepOutcome, ...]

    @property
    def passed(self) -> bool:
        return all(not it.failures for it in self.steps)


def load_scenario(path: Path) -> Scenario:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    profiles = {name: _profile(it) for name, it in data["profiles"].items()}
    return Scenario(data["name"], path.parent, profiles, tuple(data.get("candidates", ())),
                    tuple(_step(it) for it in data["steps"]))


def action_labels(result: StepResult) -> frozenset[str]:
    if result.questions:
        return frozenset(str(it.kind) for it in result.questions)
    if result.judgement is not None:
        return frozenset({str(result.judgement.action)})
    if result.stopped_reason:
        return frozenset({result.stopped_reason})
    return frozenset()


def play(scenario: Scenario, profile: str, app: Assistant, store: Store, round: int = 1) -> RunOutcome:
    app.save_profile(scenario.profiles[profile])
    for name in scenario.candidates:
        _seed_candidate(store, name, scenario.steps[0].now)
    outcomes = []
    for step in scenario.steps:
        try:
            outcomes.append(_play_step(step, app, store))
        except Exception as error:  # 실제 모델 오류도 그 회차의 실패로 표에 남긴다
            outcomes.append(StepOutcome(frozenset(), (), (f"오류: {error}",)))
            break
    return RunOutcome(scenario.name, profile, round, tuple(outcomes))


def run_scenarios(scenarios: list[Scenario], make_app, *, real: bool, repeat: int, record: bool,
                  work_root: Path) -> list[RunOutcome]:
    outcomes = []
    for scenario in scenarios:
        for profile in scenario.profiles:
            for round in range(1, repeat + 1):
                work = work_root / scenario.folder.name / profile / str(round)
                llm_dir = _llm_dir(scenario, profile, work, real, record and round == 1)
                app, store = make_app(scenario, work, llm_dir)
                outcomes.append(play(scenario, profile, app, store, round))
    return outcomes


def report(outcomes: list[RunOutcome], model: str, real: bool) -> str:
    rounds = max((it.round for it in outcomes), default=0)
    lines = [f"모델 {model} · {'실제' if real else '재생'} · {rounds}회", "",
             "| 시나리오 | 프로필 | 통과 | 모델 호출 | 입력 토큰 | 출력 토큰 | 비용 | 추천 장소 |",
             "|---|---|---|---|---|---|---|---|"]
    groups: dict[tuple[str, str], list[RunOutcome]] = {}
    for outcome in outcomes:
        groups.setdefault((outcome.scenario, outcome.profile), []).append(outcome)
    for (scenario, profile), runs in groups.items():
        steps = [step for run in runs for step in run.steps]
        passed = sum(it.passed for it in runs)
        calls = sum(it.model_calls for it in steps)
        input_tokens = sum(it.input_tokens for it in steps)
        output_tokens = sum(it.output_tokens for it in steps)
        places = Counter(place for step in steps for place in step.places)
        place_text = ", ".join(f"{name} {count}" for name, count in places.most_common())
        lines.append(f"| {scenario} | {profile} | {passed}/{len(runs)} ({passed * 100 // len(runs)}%) | {calls:,} | "
                     f"{input_tokens:,} | {output_tokens:,} | {_cost(model, input_tokens, output_tokens)} | "
                     f"{place_text} |")
    failures = [f"- {run.scenario} · {run.profile} · {run.round}회차 · {index}단계: {failure}"
                for run in outcomes for index, step in enumerate(run.steps, start=1) for failure in step.failures]
    if failures:
        lines += ["", "실패", *failures]
    return "\n".join(lines)


def _cost(model: str, input_tokens: int, output_tokens: int) -> str:
    if model not in MODEL_PRICES:
        return "-"
    input_price, output_price = MODEL_PRICES[model]
    return f"${(input_tokens * input_price + output_tokens * output_price) / 1_000_000:.3f}"


def _llm_dir(scenario: Scenario, profile: str, work: Path, real: bool, record: bool) -> Path:
    saved = scenario.folder / "llm" / profile
    if not real:
        return saved
    if record:
        shutil.rmtree(saved, ignore_errors=True)
        return saved
    return work / "llm"


def check_step(step: Step, results: list[StepResult], labels: frozenset[str], notified: list[str],
               store: Store) -> tuple[str, ...]:
    failures = []
    if step.expect and (not labels or not labels <= set(step.expect)):
        failures.append(f"행동 종류: 기대 {list(step.expect)}, 실제 {sorted(labels)}")
    shown = [it.place_name for result in results for it in result.questions]
    shown += [it.judgement.place for it in results if it.judgement is not None and it.judgement.place]
    for word in step.avoid:
        hits = [it for it in shown if normalize_place_name(word) in normalize_place_name(it)]
        if hits:
            failures.append(f"나오면 안 되는 장소: {', '.join(hits)}")
    calls = _tool_calls(results)
    failures += [f"부르지 않은 도구: {it}" for it in step.called if it not in calls]
    failures += [f"부르면 안 되는 도구: {it}" for it in step.not_called if it in calls]
    if step.candidates is not None:
        actual = sorted(normalize_place_name(it.name) for it in store.list_recommendable(step.now))
        expected = sorted(normalize_place_name(it) for it in step.candidates)
        if actual != expected:
            failures.append(f"후보: 기대 {expected}, 실제 {actual}")
    failures += [f"나오지 않은 알림: {word}" for word in step.notified
                 if not any(normalize_place_name(word) in normalize_place_name(it) for it in notified)]
    return tuple(failures)


def _play_step(step: Step, app: Assistant, store: Store) -> StepOutcome:
    results = []
    notified = []
    if step.kind == "message":
        results.append(app.start(step.value, step.now, app.new_thread_id(step.now, "message")))
    elif step.kind == "run":
        results.append(app.scheduled(step.value, step.now))
    elif step.kind == "answer":
        questions = [it for it in app.open_questions(step.now)
                     if step.place is None
                     or normalize_place_name(step.place) in normalize_place_name(it.place_name)]
        if not questions:
            raise ScenarioError(f"답할 질문이 없습니다: {step.place}")
        for question in questions:
            results.append(app.answer(question.approval_id, Answer(step.value), step.now))
        if step.rest is not None:
            for question in app.open_questions(step.now):
                results.append(app.answer(question.approval_id, Answer(step.rest), step.now))
    else:
        notified += [it.place_key for it in app.due_reminders(step.now)]
        notified += [it.text for it in app.due_alerts(step.now)]
    labels = action_labels(results[-1]) if results else frozenset()
    places = [it.place_name for result in results for it in result.questions if it.kind == ApprovalKind.DEPARTURE]
    places += [it.judgement.place for it in results
               if it.judgement is not None and it.judgement.action == Action.RECOMMEND and it.judgement.place]
    ai_messages = [it for result in results for it in result.messages if isinstance(it, AIMessage)]
    usages = [it.usage_metadata or {} for it in ai_messages]
    return StepOutcome(labels, tuple(places), check_step(step, results, labels, notified, store),
                       len(ai_messages), sum(it.get("input_tokens", 0) for it in usages),
                       sum(it.get("output_tokens", 0) for it in usages))


def _tool_calls(results: list[StepResult]) -> set[str]:
    return {call["name"] for result in results for it in result.messages if isinstance(it, AIMessage)
            for call in it.tool_calls}


def _seed_candidate(store: Store, name: str, now: datetime) -> None:
    candidate = store.propose(name, "부모")
    approval = ApprovalRequest.for_candidate(name, now, store.get_schedule())
    approval.approve(now)
    store.save_approval(approval)
    candidate.add(approval)
    store.save_candidate(candidate)


def _profile(row: dict) -> FamilyProfile:
    children = []
    for text in row["children"]:
        year, month = text.split("-")
        children.append(Child(int(year), int(month)))
    return FamilyProfile(0, tuple(children), row["region"], row["car"], row.get("preference", ""))


def _step(row: dict) -> Step:
    kinds = [it for it in INPUT_KINDS if it in row]
    if len(kinds) != 1:
        raise ScenarioError(f"단계 입력은 {', '.join(INPUT_KINDS)} 중 하나여야 합니다: {row}")
    kind = kinds[0]
    value = "" if kind == "tick" else str(row[kind])
    answers = {it.value for it in Answer}
    if kind == "answer" and value not in answers:
        raise ScenarioError(f"없는 답입니다: {value}")
    rest = row.get("rest")
    if rest is not None and rest not in answers:
        raise ScenarioError(f"없는 답입니다: {rest}")
    if kind == "run" and value not in ("search", "recommend"):
        raise ScenarioError(f"없는 예약 실행입니다: {value}")
    candidates = row.get("candidates")
    return Step(parse_arrival(row["now"]), kind, value, row.get("place"), tuple(row.get("expect", ())),
                tuple(row.get("avoid", ())), tuple(row.get("called", ())), tuple(row.get("not_called", ())),
                tuple(candidates) if candidates is not None else None, tuple(row.get("notified", ())), rest)
