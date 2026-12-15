import threading
from datetime import date, datetime, time

import pytest

from airang.domain import (
    KST,
    Alert,
    AlertStatus,
    ApprovalKind,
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
    alert_key,
)
from airang.store import PausedCall, Store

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
        children=(Child(birth_year=2022, birth_month=3, name="지우"), Child(birth_year=2024, birth_month=11, name="서준")),
        region="성동구",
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


def _paused_question(store, place_name="서울숲"):
    approval = ApprovalRequest.for_candidate(place_name, NOW, Schedule())
    store.save_approval(approval)
    call = PausedCall(
        approval_id=approval.id, thread_id="20261209-2030-search", interrupt_id="interrupt-1",
        place_name=place_name, message=f"{place_name}을 후보에 추가할까요?",
    )
    store.save_paused_call(call)
    return approval, call


@pytest.mark.parametrize(
    ("checked_at", "visible"),
    [
        (datetime(2026, 12, 16, 19, 59, tzinfo=KST), True),
        (datetime(2026, 12, 16, 20, 0, tzinfo=KST), False),
    ],
    ids=["만료 전에는 보인다", "만료 시각부터는 보이지 않는다"],
)
def test_열린_질문은_만료_전_대기_요청만_보인다(store, checked_at, visible):
    approval, call = _paused_question(store)

    questions = store.list_open_questions(checked_at)

    assert questions == ([(approval, call)] if visible else [])


@pytest.mark.parametrize("answer", ["approve", "reject"], ids=["승인", "거절"])
def test_답한_질문은_열린_질문_목록에_없다(store, answer):
    approval, _ = _paused_question(store)
    getattr(approval, answer)(NOW)
    store.save_approval(approval)

    questions = store.list_open_questions(NOW)

    assert questions == []


def test_멈춘_도구_호출은_저장소를_다시_열어도_승인_요청_번호로_읽는다(tmp_path):
    path = tmp_path / "test.db"
    _, call = _paused_question(Store(path))

    reopened = Store(path)

    assert reopened.get_paused_call(call.approval_id) == call


def _answered_candidate_question(store, answer, place_name="서울숲"):
    approval = ApprovalRequest.for_candidate(place_name, NOW, Schedule())
    if answer is not None:
        getattr(approval, answer)(NOW)
    store.save_approval(approval)
    return approval


@pytest.mark.parametrize(
    ("kind", "approved_place", "found"),
    [
        (ApprovalKind.CANDIDATE_ADD, "서울숲", True),
        (ApprovalKind.DEPARTURE, "서울숲", False),
        (ApprovalKind.CANDIDATE_ADD, "남산", False),
    ],
    ids=["같은 종류면 찾는다", "같은 장소라도 다른 종류면 찾지 않는다", "같은 종류라도 다른 장소면 찾지 않는다"],
)
def test_승인된_요청은_같은_종류와_같은_장소_키로만_찾는다(store, kind, approved_place, found):
    approval = _answered_candidate_question(store, "approve", approved_place)

    result = store.find_approved(kind, "서울숲")

    assert result == (approval if found else None)


def test_대기_중이거나_거절된_요청은_승인된_요청으로_찾지_않는다(store):
    _answered_candidate_question(store, None)
    _answered_candidate_question(store, "reject")

    result = store.find_approved(ApprovalKind.CANDIDATE_ADD, "서울숲")

    assert result is None


def test_승인된_요청이_여럿이면_번호가_가장_큰_요청을_찾는다(store):
    _answered_candidate_question(store, "approve")
    latest = _answered_candidate_question(store, "approve")

    result = store.find_approved(ApprovalKind.CANDIDATE_ADD, "서울숲")

    assert result == latest


def _saved_alert(store, text="체육복", notify_at=datetime(2026, 12, 21, 20, 0, tzinfo=KST),
                 status=AlertStatus.SCHEDULED, weekly=False, approval_id=1):
    alert = Alert(text=text, due_date=notify_at.date(), notify_at=notify_at, weekly=weekly,
                  approval_id=approval_id, status=status)
    store.save_alert(alert)
    return alert


def test_예약된_일정_알림만_알림_시각_순서로_조회되고_보냄과_멈춤_알림은_빠진다(store):
    # arrange
    _saved_alert(store, "도시락", datetime(2026, 12, 22, 7, 30, tzinfo=KST), approval_id=1)
    _saved_alert(store, "체육복", datetime(2026, 12, 21, 20, 0, tzinfo=KST), approval_id=2)
    _saved_alert(store, "우산", datetime(2026, 12, 20, 20, 0, tzinfo=KST), AlertStatus.SENT, approval_id=3)
    _saved_alert(store, "색연필", datetime(2026, 12, 19, 20, 0, tzinfo=KST), AlertStatus.STOPPED, approval_id=4)

    # act
    alerts = store.list_scheduled_alerts()

    # assert
    assert [it.text for it in alerts] == ["체육복", "도시락"]


def test_일정_알림은_내용_보내는_날짜_알림_시각_매주_여부_승인_번호가_그대로_저장된다(tmp_path):
    # arrange
    path = tmp_path / "test.db"
    alert = Alert(text="체육복 챙기기", due_date=date(2026, 12, 18),
                  notify_at=datetime(2026, 12, 17, 20, 0, tzinfo=KST), weekly=True, approval_id=7)

    # act
    Store(path).save_alert(alert)

    # assert
    assert alert.id is not None
    assert Store(path).list_scheduled_alerts() == [alert]


def test_저장한_일정_알림을_다시_저장하면_새로_생기지_않고_갱신된다(store):
    # arrange
    alert = _saved_alert(store, weekly=True)
    alert.notify_at = datetime(2026, 12, 28, 20, 0, tzinfo=KST)

    # act
    store.save_alert(alert)

    # assert
    assert store.list_scheduled_alerts() == [alert]


def test_승인_번호로_일정_알림을_이미_등록했는지_알_수_있다(store):
    # arrange
    _saved_alert(store, approval_id=3)
    before = store.has_alert_for_approval(7)
    _saved_alert(store, approval_id=7)

    # act
    after = store.has_alert_for_approval(7)

    # assert
    assert (before, after) == (False, True)


@pytest.mark.parametrize(
    ("status", "due_date", "expected"),
    [
        (AlertStatus.SCHEDULED, date(2026, 12, 21), True),
        (AlertStatus.STOPPED, date(2026, 12, 21), False),
        (AlertStatus.SCHEDULED, date(2026, 12, 28), False),
    ],
    ids=["예약된 알림은 있다", "멈춘 알림은 없다", "보내는 날짜가 다르면 없다"],
)
def test_같은_알림_키의_예약된_일정_알림이_있는지_알_수_있다(store, status, due_date, expected):
    # arrange
    _saved_alert(store, "체육복 챙기기", datetime(2026, 12, 21, 20, 0, tzinfo=KST), status)

    # act
    found = store.has_scheduled_alert(alert_key("체육복챙기기", due_date))

    # assert
    assert found is expected


@pytest.mark.parametrize(
    ("checked_at", "expected"),
    [
        (datetime(2026, 12, 21, 19, 59, tzinfo=KST), True),
        (datetime(2026, 12, 21, 20, 0, tzinfo=KST), False),
    ],
    ids=["알림 시각 전에는 대기 중", "알림 시각부터는 대기 아님"],
)
def test_답을_기다리는_일정_알림_질문이_있으면_다시_묻지_않고_알림_시각이_지나면_다시_묻는다(store, checked_at, expected):
    # arrange
    due_date = date(2026, 12, 22)
    store.save_approval(ApprovalRequest.for_alert(
        "체육복", due_date, datetime(2026, 12, 21, 20, 0, tzinfo=KST), NOW))

    # act
    pending = store.has_pending_question(alert_key("체육복", due_date), checked_at, ApprovalKind.SCHEDULE_ALERT)

    # assert
    assert pending is expected


def test_여러_스레드가_동시에_프로필을_읽어도_모두_저장된_프로필을_받는다(tmp_path):
    store = Store(tmp_path / "test.db")
    profile = FamilyProfile(chat_id=1, children=(Child(2022, 3),), region="성동구", has_car=True)
    store.save_profile(profile)
    start = threading.Barrier(8)
    read = []

    def reader():
        start.wait()
        for _ in range(500):
            try:
                read.append(store.get_profile())
            except Exception as error:
                read.append(error)

    threads = [threading.Thread(target=reader) for _ in range(8)]
    for it in threads:
        it.start()
    for it in threads:
        it.join()

    assert [it for it in read if it != profile] == []


def test_이름_칸이_없던_예전_저장소도_열리고_아이_이름은_빈_값으로_읽힌다(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE profile (id INTEGER PRIMARY KEY CHECK (id = 1), chat_id INTEGER NOT NULL, region TEXT NOT NULL,"
        " has_car INTEGER NOT NULL, preference TEXT);"
        "CREATE TABLE children (birth_year INTEGER NOT NULL, birth_month INTEGER NOT NULL);"
        "INSERT INTO profile VALUES (1, 0, '성동구', 1, '');"
        "INSERT INTO children VALUES (2022, 3);")
    conn.commit()
    conn.close()

    profile = Store(path).get_profile()

    assert profile.children == (Child(2022, 3, ""),)
