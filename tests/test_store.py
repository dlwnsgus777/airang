from datetime import date, datetime, time

import pytest

from airang.domain import (
    KST,
    ApprovalRequest,
    Candidate,
    CandidateStatus,
    Child,
    FamilyProfile,
    NeverAgainError,
    Reminder,
    ReminderStatus,
    Schedule,
    SentRecommendation,
)
from airang.store import Store

NOW = datetime(2026, 12, 9, 20, 30, tzinfo=KST)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "test.db")


def test_같은_장소를_두_번_제안하면_후보는_하나다(store):
    store.propose("서울숲", "https://blog.example/1")

    store.propose("서울 숲", "부모")

    candidates = store.list_askable(NOW)
    assert [it.key for it in candidates] == ["서울숲"]


def test_다시_보지_않기_장소를_다시_제안하면_거부되고_상태가_그대로_남는다(store):
    store.save_candidate(Candidate(name="서울숲", source="부모", status=CandidateStatus.NEVER))

    with pytest.raises(NeverAgainError, match="서울숲"):
        store.propose("서울 숲", "https://blog.example/1")

    assert store.get_candidate("서울숲").status == CandidateStatus.NEVER


def test_추천_목록에는_추가됐고_패스_기한이_지난_장소만_나온다(store):
    store.save_candidate(Candidate(name="서울숲", source="부모", status=CandidateStatus.ADDED))
    store.save_candidate(Candidate(
        name="어린이대공원", source="부모", status=CandidateStatus.ADDED,
        passed_until=datetime(2026, 12, 9, 20, 30, tzinfo=KST),
    ))
    store.save_candidate(Candidate(
        name="국립중앙박물관", source="부모", status=CandidateStatus.ADDED,
        passed_until=datetime(2026, 12, 9, 20, 31, tzinfo=KST),
    ))
    store.save_candidate(Candidate(name="북서울꿈의숲", source="부모", status=CandidateStatus.PROPOSED))

    recommendable = store.list_recommendable(NOW)

    assert {it.name for it in recommendable} == {"서울숲", "어린이대공원"}


@pytest.mark.parametrize(
    ("checked_at", "expected"),
    [
        (datetime(2026, 12, 16, 19, 59, tzinfo=KST), True),
        (datetime(2026, 12, 16, 20, 0, tzinfo=KST), False),
    ],
    ids=["만료 전에는 대기 중", "다음 탐색 예정 시각부터는 대기 아님"],
)
def test_답을_기다리는_질문이_있는_장소는_다시_묻지_않고_질문이_만료되면_다시_묻는다(store, checked_at, expected):
    store.save_approval(ApprovalRequest.for_candidate("서울숲", NOW, Schedule()))

    pending = store.has_pending_question("서울 숲", checked_at)

    assert pending is expected


def test_저장한_내용은_저장소를_다시_열어도_남아_있다(tmp_path):
    path = tmp_path / "test.db"
    profile = FamilyProfile(
        chat_id=1234,
        children=(Child(birth_year=2022, birth_month=3), Child(birth_year=2024, birth_month=11)),
        district="성동구",
        has_car=True,
        preference="실내 선호",
    )
    schedule = Schedule(search_weekday=3, search_time=time(21, 0), notifications_on=False)
    candidate = Candidate(
        name="서울숲", source="부모", status=CandidateStatus.ADDED,
        passed_until=datetime(2026, 12, 16, 20, 0, tzinfo=KST),
    )
    approval = ApprovalRequest.for_candidate("어린이대공원", NOW, Schedule())
    departure_at = datetime(2026, 12, 12, 11, 0, tzinfo=KST)
    sent = SentRecommendation(weekend=date(2026, 12, 12), place_key="서울숲", arrival=time(11, 0))
    first = Store(path)
    first.save_profile(profile)
    first.save_schedule(schedule)
    first.save_candidate(candidate)
    first.save_approval(approval)
    first.save_reminder(Reminder(place_key="서울숲", departure_at=departure_at))
    first.add_memory("첫째는 물놀이를 좋아한다", NOW)
    first.add_memory("둘째는 낮잠을 13시에 잔다", datetime(2026, 12, 9, 20, 31, tzinfo=KST))
    first.mark_weekend_busy(date(2026, 12, 19))
    first.record_recommendation(sent)

    reopened = Store(path)

    assert reopened.get_profile() == profile
    assert reopened.get_schedule() == schedule
    assert reopened.get_candidate("서울숲") == candidate
    assert reopened.get_approval(approval.id) == approval
    reminders = reopened.list_scheduled_reminders()
    assert [(it.place_key, it.departure_at, it.status) for it in reminders] == [
        ("서울숲", departure_at, ReminderStatus.SCHEDULED)
    ]
    assert reopened.list_memories() == ["첫째는 물놀이를 좋아한다", "둘째는 낮잠을 13시에 잔다"]
    assert reopened.busy_weekends() == {date(2026, 12, 19)}
    assert reopened.sent_recommendations(date(2026, 12, 12)) == [sent]


def test_예약_시각을_저장한_적이_없으면_기본_시각과_알림_켬을_돌려준다(store):
    schedule = store.get_schedule()

    assert schedule == Schedule()
    assert schedule.notifications_on is True
