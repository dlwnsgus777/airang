from datetime import date, datetime, time

import pytest

from airang.assistant.judgement import PROFILE_QUESTION, Action, Evidence, Judgement, ReviewContext, review_judgement
from airang.domain import (
    KST,
    ApprovalRequest,
    Child,
    FamilyProfile,
    Schedule,
    SentRecommendation,
    check_weekend_recommendation,
    normalize_place_name,
)
from airang.store import Store
from airang.tools.crowd import CrowdResult, CrowdStatus

NOW = datetime(2026, 12, 12, 8, 0, tzinfo=KST)
PROFILE = FamilyProfile(chat_id=1, children=(Child(2021, 6),), region="성남시 분당구", has_car=True)


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


def _context(profile=PROFILE, candidate=None, busy_weekends=None, sent=None, crowd_results=()):
    return ReviewContext(now=NOW, profile=profile, candidate=candidate, crowd_results=crowd_results,
                         busy_weekends=busy_weekends or set(), sent=sent or [])


def _sent(weekend, hour):
    return SentRecommendation(weekend, normalize_place_name("서울숲"), time(hour, 0))


def _candidate(tmp_path, change):
    store = Store(tmp_path / "test.db")
    candidate = store.propose("서울숲", "부모")
    approval = ApprovalRequest.for_candidate("서울숲", NOW, Schedule())
    approval.approve(NOW)
    candidate.add(approval)
    change(candidate)
    store.save_candidate(candidate)
    return store.get_candidate("서울숲")


def _recommendation(place="서울숲", arrival_at="2026-12-12 11:00"):
    return Judgement(action=Action.RECOMMEND, reason="날씨가 맑다", message="서울숲 어때요?",
                     place=place, arrival_at=arrival_at)


def test_프로필이_없으면_추천을_프로필_질문으로_바꾼다():
    judgement = _recommendation()

    reviewed, corrections = review_judgement(judgement, _context(profile=None))

    assert reviewed.action == Action.ASK
    assert reviewed.message == PROFILE_QUESTION
    assert [it.rule for it in corrections] == ["프로필 없음"]


def test_프로필이_없어도_답변은_그대로_둔다():
    judgement = Judgement(action=Action.ANSWER, reason="질문에 답한다", message="서울숲은 성동구에 있어요.")

    reviewed, corrections = review_judgement(judgement, _context(profile=None))

    assert reviewed == judgement
    assert corrections == ()


@pytest.mark.parametrize(
    "place, arrival_at",
    [
        pytest.param(None, "2026-12-12 11:00", id="장소 없음"),
        pytest.param("서울숲", "12월 12일 11시", id="도착 시각 형식 틀림"),
    ],
)
def test_장소나_도착_시각이_없는_추천은_보류로_바꾼다(place, arrival_at):
    judgement = _recommendation(place=place, arrival_at=arrival_at)

    reviewed, corrections = review_judgement(judgement, _context())

    assert reviewed.action == Action.HOLD
    assert reviewed.message == ""
    assert [it.rule for it in corrections] == ["추천 정보 부족"]


def test_프로필과_장소와_도착_시각이_있는_추천은_그대로_둔다():
    judgement = _recommendation()

    reviewed, corrections = review_judgement(judgement, _context())

    assert reviewed == judgement
    assert corrections == ()


THIS_WEEKEND = date(2026, 12, 12)
LAST_WEEKEND = date(2026, 12, 5)


@pytest.mark.parametrize(
    "busy_weekends, sent",
    [
        pytest.param({THIS_WEEKEND}, [], id="부모가 그 주말에 일정이 있음"),
        pytest.param(set(), [_sent(THIS_WEEKEND, 11)], id="같은 주말 같은 장소 같은 시각 추천을 이미 보냄"),
    ],
)
def test_주말_일정이_있거나_같은_주말에_같은_추천을_보냈으면_추천을_침묵으로_바꾼다(busy_weekends, sent):
    judgement = _recommendation(arrival_at="2026-12-12 11:00")
    expected_reason = check_weekend_recommendation(THIS_WEEKEND, "서울숲", time(11, 0), busy_weekends, sent).reason

    reviewed, corrections = review_judgement(judgement, _context(busy_weekends=busy_weekends, sent=sent))

    assert reviewed.action == Action.SILENT
    assert reviewed.message == ""
    assert [it.detail for it in corrections] == [expected_reason]


@pytest.mark.parametrize(
    "arrival_at, sent",
    [
        pytest.param("2026-12-12 12:00", [_sent(THIS_WEEKEND, 11)], id="같은 주말 같은 장소지만 도착 시각이 다름"),
        pytest.param("2026-12-12 11:00", [_sent(LAST_WEEKEND, 11)], id="지난 주말에 보낸 같은 추천"),
    ],
)
def test_같은_주말에_같은_장소와_시각으로_보낸_추천이_아니면_추천을_그대로_둔다(arrival_at, sent):
    judgement = _recommendation(arrival_at=arrival_at)

    reviewed, corrections = review_judgement(judgement, _context(sent=sent))

    assert reviewed == judgement
    assert corrections == ()


@pytest.mark.parametrize(
    "busy_weekends",
    [
        pytest.param({LAST_WEEKEND}, id="지난 주말에 일정이 있음"),
        pytest.param({date(2026, 12, 19)}, id="다음 주말에 일정이 있음"),
    ],
)
def test_다른_주말에_일정이_있으면_추천을_그대로_둔다(busy_weekends):
    judgement = _recommendation(arrival_at="2026-12-12 11:00")

    reviewed, corrections = review_judgement(judgement, _context(busy_weekends=busy_weekends))

    assert reviewed == judgement
    assert corrections == ()


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda it: it.never_again(), id="다시 보지 않기"),
        pytest.param(lambda it: it.pass_until(datetime(2026, 12, 16, 20, 0, tzinfo=KST)), id="이번엔 패스 기한 안"),
    ],
)
def test_거절된_후보는_추천하지_않고_침묵으로_바꾼다(tmp_path, change):
    candidate = _candidate(tmp_path, change)
    judgement = _recommendation()

    reviewed, corrections = review_judgement(judgement, _context(candidate=candidate))

    assert reviewed.action == Action.SILENT
    assert reviewed.message == ""
    assert len(corrections) == 1


def test_패스_기한이_지난_후보는_추천을_그대로_둔다(tmp_path):
    candidate = _candidate(tmp_path, lambda it: it.pass_until(datetime(2026, 12, 12, 7, 59, tzinfo=KST)))
    judgement = _recommendation()

    reviewed, corrections = review_judgement(judgement, _context(candidate=candidate))

    assert reviewed == judgement
    assert corrections == ()


def _crowd_judgement(action, place="서울숲", crowd_level="여유"):
    message = "서울숲 어때요?" if action == Action.RECOMMEND else "서울숲은 지금 한산해요."
    return Judgement(action=action, reason="혼잡도가 낮다", message=message,
                     place="서울숲", arrival_at="2026-12-12 11:00",
                     evidence=[Evidence(place=place, crowd_level=crowd_level)])


@pytest.mark.parametrize("action", [Action.RECOMMEND, Action.ANSWER])
@pytest.mark.parametrize(
    "crowd_results",
    [
        pytest.param((), id="혼잡도 결과 없음"),
        pytest.param((CrowdResult("서울숲", CrowdStatus.NOT_COVERED),), id="혼잡도 정보 없는 장소"),
        pytest.param((CrowdResult("서울숲", CrowdStatus.UNAVAILABLE),), id="혼잡도 확인 불가"),
    ],
)
def test_이번_실행에서_혼잡도를_받지_못한_장소의_혼잡도_근거는_비우고_메시지에_알린다(action, crowd_results):
    judgement = _crowd_judgement(action)

    reviewed, corrections = review_judgement(judgement, _context(crowd_results=crowd_results))

    assert reviewed.action == action
    assert reviewed.evidence[0].crowd_level is None
    assert reviewed.message == f"{judgement.message} 서울숲은 혼잡도 정보가 없어요."
    assert [it.rule for it in corrections] == ["혼잡도 근거 없음"]


@pytest.mark.parametrize("action", [Action.RECOMMEND, Action.ANSWER])
@pytest.mark.parametrize(
    ("crowd_level", "crowd_results"),
    [
        pytest.param("확인 불가", (CrowdResult("서울숲", CrowdStatus.UNAVAILABLE),), id="확인 불가라고 적음"),
        pytest.param("혼잡도 정보 없음", (CrowdResult("서울숲", CrowdStatus.NOT_COVERED),), id="혼잡도 정보 없음이라고 적음"),
        pytest.param("", (CrowdResult("서울숲", CrowdStatus.NOT_COVERED),), id="빈 값을 적음"),
    ],
)
def test_혼잡도_근거에_단계_대신_받은_상태나_빈_값을_적으면_근거는_비우고_메시지에는_알리지_않는다(action, crowd_level, crowd_results):
    judgement = _crowd_judgement(action, crowd_level=crowd_level)

    reviewed, corrections = review_judgement(judgement, _context(crowd_results=crowd_results))

    assert reviewed.evidence[0].crowd_level is None
    assert reviewed.message == judgement.message
    assert [it.rule for it in corrections] == ["혼잡도 근거 없음"]


@pytest.mark.parametrize("action", [Action.RECOMMEND, Action.ANSWER])
def test_혼잡도_근거가_받은_혼잡도_단계와_다르면_받은_단계로_바꾼다(action):
    judgement = _crowd_judgement(action, crowd_level="여유")
    crowd_results = (CrowdResult("서울숲", CrowdStatus.FORECAST, level="약간 붐빔"),)

    reviewed, corrections = review_judgement(judgement, _context(crowd_results=crowd_results))

    assert reviewed.evidence[0].crowd_level == "약간 붐빔"
    assert reviewed.message == judgement.message
    assert [it.rule for it in corrections] == ["혼잡도 단계 다름"]


@pytest.mark.parametrize(
    "crowd_result, evidence_place",
    [
        pytest.param(CrowdResult("서울숲", CrowdStatus.FORECAST, level="여유"), "서울숲", id="장소 이름이 같음"),
        pytest.param(CrowdResult("성수 서울숲", CrowdStatus.FORECAST, official_name="서울숲공원", level="여유"),
                     "서울숲 공원", id="공식 이름과 띄어쓰기만 다름"),
    ],
)
def test_받은_혼잡도와_같은_단계의_혼잡도_근거는_그대로_둔다(crowd_result, evidence_place):
    judgement = _crowd_judgement(Action.RECOMMEND, place=evidence_place, crowd_level="여유")

    reviewed, corrections = review_judgement(judgement, _context(crowd_results=(crowd_result,)))

    assert reviewed == judgement
    assert corrections == ()


def test_혼잡도_단계가_없는_근거는_혼잡도를_검사하지_않는다():
    judgement = _crowd_judgement(Action.RECOMMEND, crowd_level=None)

    reviewed, corrections = review_judgement(judgement, _context(crowd_results=()))

    assert reviewed == judgement
    assert corrections == ()


def test_추천이_다른_행동으로_바뀌면_혼잡도_근거는_검사하지_않는다():
    judgement = _crowd_judgement(Action.RECOMMEND, crowd_level="여유")

    reviewed, corrections = review_judgement(judgement, _context(profile=None, crowd_results=()))

    assert reviewed.action == Action.ASK
    assert reviewed.message == PROFILE_QUESTION
    assert reviewed.evidence[0].crowd_level == "여유"
    assert [it.rule for it in corrections] == ["프로필 없음"]


def test_판단_근거에는_블로그_링크_칸이_없다():
    assert "blog_link" not in Evidence.model_fields
