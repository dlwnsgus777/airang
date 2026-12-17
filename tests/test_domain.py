from datetime import date, datetime, time

import pytest

from airang.domain import (
    KST,
    Age,
    Alert,
    AlertStatus,
    Answer,
    ApprovalClosedError,
    ApprovalExpiredError,
    ApprovalKind,
    ApprovalRequest,
    ApprovalStatus,
    Candidate,
    CandidateStatus,
    Child,
    FamilyProfile,
    InvalidProfileError,
    NeverAgainError,
    NotApprovedError,
    Reminder,
    Schedule,
    SentRecommendation,
    alert_key,
    alert_time,
    check_scheduled_run,
    check_weekend_recommendation,
    normalize_place_name,
    require_kst,
    weekend_of,
)


def make_profile(region="성동구", children=(Child(birth_year=2022, birth_month=3),)):
    return FamilyProfile(chat_id=1, children=children, region=region, has_car=True)


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 2, 28), Age(years=3, months=11)),
        (date(2026, 3, 1), Age(years=4, months=0)),
    ],
    ids=["출생 월 1일 전날에는 3년 11개월", "출생 월 1일에는 4년 0개월"],
)
def test_출생_연월로_만_나이를_년과_개월로_계산한다(today, expected):
    # arrange
    child = Child(birth_year=2022, birth_month=3)

    # act
    age = child.age(today)

    # assert
    assert age == expected


@pytest.mark.parametrize(
    "region",
    ["서울특별시 성동구", "경기도 성남시 분당구"],
    ids=["서울의 구", "서울 밖의 구"],
)
def test_사는_곳이_전국의_시군구이면_가족_프로필이_만들어진다(region):
    # arrange (parametrize)

    # act
    profile = make_profile(region=region)

    # assert
    assert profile.region == region


@pytest.mark.parametrize("region", ["", "  "], ids=["빈 문자열", "공백뿐"])
def test_사는_곳이_비어_있으면_가족_프로필을_만들_수_없다(region):
    # arrange (parametrize)

    # act / assert
    with pytest.raises(InvalidProfileError, match="사는 곳"):
        make_profile(region=region)


def test_자녀가_한_명도_없으면_가족_프로필을_만들_수_없다():
    # arrange
    children = ()

    # act / assert
    with pytest.raises(InvalidProfileError, match="자녀"):
        make_profile(children=children)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 9, 19, 59, tzinfo=KST), datetime(2026, 12, 9, 20, 0, tzinfo=KST)),
        (datetime(2026, 12, 9, 20, 0, tzinfo=KST), datetime(2026, 12, 16, 20, 0, tzinfo=KST)),
    ],
    ids=["탐색 시각 1분 전이면 오늘 탐색 시각", "탐색 시각과 같으면 다음 주 탐색 시각"],
)
def test_다음_탐색_예정_시각은_지금_이후_가장_가까운_탐색_요일과_시각이다(now, expected):
    # arrange
    schedule = Schedule()

    # act
    next_search = schedule.next_search_at(now)

    # assert
    assert next_search == expected


def test_시간대가_없는_시각은_받지_않는다():
    # arrange
    naive = datetime(2026, 12, 9, 20, 0)

    # act / assert
    with pytest.raises(ValueError, match="시간대"):
        require_kst(naive)


@pytest.mark.parametrize(
    ("has_profile", "notifications_on", "reason_word"),
    [
        (False, True, "프로필"),
        (True, False, "알림"),
    ],
    ids=["프로필이 없으면 예약 실행 불가", "알림을 끄면 예약 실행 불가"],
)
def test_프로필이_없거나_알림을_끄면_예약_실행을_하지_않는다(has_profile, notifications_on, reason_word):
    # arrange
    profile = make_profile() if has_profile else None
    schedule = Schedule(notifications_on=notifications_on)

    # act
    verdict = check_scheduled_run(profile, schedule)

    # assert
    assert verdict.allowed is False
    assert reason_word in verdict.reason


def test_프로필이_있고_알림을_켜면_예약_실행을_한다():
    # arrange
    profile = make_profile()
    schedule = Schedule(notifications_on=True)

    # act
    verdict = check_scheduled_run(profile, schedule)

    # assert
    assert verdict.allowed is True


def make_candidate(name="서울숲", status=CandidateStatus.PROPOSED):
    return Candidate(name=name, source="부모", status=status)


@pytest.mark.parametrize(
    ("name_a", "name_b", "same"),
    [
        ("서울 숲", "서울숲", True),
        ("서울숲", "서울숲공원", False),
    ],
    ids=["공백만 다르면 같은 장소", "이름이 다르면 다른 장소"],
)
def test_공백만_다른_이름은_같은_장소로_보고_다른_이름은_다른_장소로_본다(name_a, name_b, same):
    # arrange
    candidate_a = make_candidate(name=name_a)
    candidate_b = make_candidate(name=name_b)

    # act
    keys_match = candidate_a.key == candidate_b.key

    # assert
    assert keys_match is same
    assert candidate_a.key == normalize_place_name(name_a)


def test_다시_보지_않기_장소는_다시_제안할_수_없다():
    # arrange
    candidate = make_candidate()
    candidate.never_again()

    # act / assert
    with pytest.raises(NeverAgainError, match="서울숲"):
        candidate.propose_again()


@pytest.mark.parametrize(
    ("status", "check"),
    [
        (CandidateStatus.ADDED, Candidate.is_recommendable),
        (CandidateStatus.PROPOSED, Candidate.is_askable),
    ],
    ids=[
        "추가된 장소도 다시 보지 않기 후에는 추천하지 않는다",
        "제안된 장소도 다시 보지 않기 후에는 묻지 않는다",
    ],
)
def test_다시_보지_않기_장소는_추천과_질문에서_빠진다(status, check):
    # arrange
    candidate = make_candidate(status=status)
    candidate.never_again()
    now = datetime(2026, 12, 9, 20, 30, tzinfo=KST)

    # act
    result = check(candidate, now)

    # assert
    assert result is False


@pytest.mark.parametrize(
    ("status", "check", "now", "expected"),
    [
        (CandidateStatus.ADDED, Candidate.is_recommendable, datetime(2026, 12, 16, 19, 59, tzinfo=KST), False),
        (CandidateStatus.PROPOSED, Candidate.is_askable, datetime(2026, 12, 16, 19, 59, tzinfo=KST), False),
        (CandidateStatus.ADDED, Candidate.is_recommendable, datetime(2026, 12, 16, 20, 0, tzinfo=KST), True),
        (CandidateStatus.PROPOSED, Candidate.is_askable, datetime(2026, 12, 16, 20, 0, tzinfo=KST), True),
    ],
    ids=[
        "패스 기한 1분 전에는 추가된 장소를 추천하지 않는다",
        "패스 기한 1분 전에는 제안된 장소를 묻지 않는다",
        "패스 기한과 같은 시각부터 추가된 장소를 추천한다",
        "패스 기한과 같은 시각부터 제안된 장소를 묻는다",
    ],
)
def test_이번엔_패스_장소는_패스_기한_전까지_추천과_질문에서_빠진다(status, check, now, expected):
    # arrange
    candidate = make_candidate(status=status)
    candidate.pass_until(datetime(2026, 12, 16, 20, 0, tzinfo=KST))

    # act
    result = check(candidate, now)

    # assert
    assert result is expected


def test_제외된_장소는_다시_제안하면_후보가_된다():
    # arrange
    candidate = make_candidate()
    candidate.exclude("휴관")

    # act
    candidate.propose_again()

    # assert
    assert candidate.status == CandidateStatus.PROPOSED
    assert candidate.exclude_reason is None


def test_추가된_장소를_다시_제안해도_추가된_상태가_유지된다():
    # arrange
    candidate = make_candidate(status=CandidateStatus.ADDED)

    # act
    candidate.propose_again()

    # assert
    assert candidate.status == CandidateStatus.ADDED


def make_approval(kind=ApprovalKind.CANDIDATE_ADD, target="서울숲", status=ApprovalStatus.APPROVED):
    return ApprovalRequest(
        kind=kind,
        target=target,
        created_at=datetime(2026, 12, 9, 20, 30, tzinfo=KST),
        expires_at=datetime(2026, 12, 16, 20, 0, tzinfo=KST),
        status=status,
    )


@pytest.mark.parametrize(
    ("approval", "act"),
    [
        (make_approval(status=ApprovalStatus.PENDING), lambda it: make_candidate().add(it)),
        (make_approval(status=ApprovalStatus.REJECTED), lambda it: make_candidate().add(it)),
        (make_approval(target="어린이대공원"), lambda it: make_candidate().add(it)),
        (make_approval(kind=ApprovalKind.DEPARTURE), lambda it: make_candidate().add(it)),
        (make_approval(kind=ApprovalKind.DEPARTURE, status=ApprovalStatus.PENDING), Reminder.schedule),
        (make_approval(kind=ApprovalKind.DEPARTURE, status=ApprovalStatus.REJECTED), Reminder.schedule),
        (make_approval(kind=ApprovalKind.CANDIDATE_ADD), Reminder.schedule),
    ],
    ids=[
        "대기 중인 요청으로는 후보를 추가할 수 없다",
        "거절된 요청으로는 후보를 추가할 수 없다",
        "다른 장소의 승인으로는 후보를 추가할 수 없다",
        "출발 알림 승인으로는 후보를 추가할 수 없다",
        "대기 중인 요청으로는 출발 알림을 등록할 수 없다",
        "거절된 요청으로는 출발 알림을 등록할 수 없다",
        "후보 추가 승인으로는 출발 알림을 등록할 수 없다",
    ],
)
def test_승인되지_않은_요청으로는_후보를_추가하거나_출발_알림을_등록할_수_없다(approval, act):
    # arrange (parametrize)

    # act / assert
    with pytest.raises(NotApprovedError):
        act(approval)


def test_같은_장소의_후보_추가가_승인되면_후보가_추가된다():
    # arrange
    candidate = make_candidate(name="서울 숲")
    approval = make_approval(target="서울숲")

    # act
    candidate.add(approval)

    # assert
    assert candidate.status == CandidateStatus.ADDED


def test_다시_보지_않기_장소는_승인이_있어도_후보로_추가되지_않는다():
    # arrange
    candidate = make_candidate()
    candidate.never_again()
    approval = make_approval()

    # act / assert
    with pytest.raises(NeverAgainError, match="서울숲"):
        candidate.add(approval)
    assert candidate.status == CandidateStatus.NEVER


def make_candidate_approval():
    return ApprovalRequest.for_candidate("서울숲", now=datetime(2026, 12, 9, 20, 30, tzinfo=KST), schedule=Schedule())


def test_후보_추가_질문은_다음_탐색_예정_시각_전까지_승인할_수_있다():
    # arrange
    approval = make_candidate_approval()

    # act
    approval.approve(datetime(2026, 12, 16, 19, 59, tzinfo=KST))

    # assert
    assert approval.status == ApprovalStatus.APPROVED


def test_후보_추가_질문은_다음_탐색_예정_시각에_만료된다():
    # arrange
    approval = make_candidate_approval()

    # act / assert
    with pytest.raises(ApprovalExpiredError):
        approval.approve(datetime(2026, 12, 16, 20, 0, tzinfo=KST))


def make_departure_approval():
    return ApprovalRequest.for_departure(
        "서울숲",
        departure_at=datetime(2026, 12, 12, 11, 0, tzinfo=KST),
        now=datetime(2026, 12, 12, 8, 0, tzinfo=KST),
    )


def test_출발_시각_전에_승인한_출발_알림은_등록된다():
    # arrange
    approval = make_departure_approval()
    approval.approve(datetime(2026, 12, 12, 10, 59, tzinfo=KST))

    # act
    reminder = Reminder.schedule(approval)

    # assert
    assert reminder.place_key == "서울숲"
    assert reminder.departure_at == datetime(2026, 12, 12, 11, 0, tzinfo=KST)


def test_출발_시각이_지난_출발_알림_승인은_실행되지_않는다():
    # arrange
    approval = make_departure_approval()

    # act / assert
    with pytest.raises(ApprovalExpiredError):
        approval.approve(datetime(2026, 12, 12, 11, 0, tzinfo=KST))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (ApprovalRequest.approve, ApprovalRequest.approve),
        (ApprovalRequest.approve, ApprovalRequest.reject),
        (ApprovalRequest.reject, ApprovalRequest.approve),
        (ApprovalRequest.reject, ApprovalRequest.reject),
    ],
    ids=[
        "승인한 요청은 다시 승인할 수 없다",
        "승인한 요청은 거절할 수 없다",
        "거절한 요청은 승인할 수 없다",
        "거절한 요청은 다시 거절할 수 없다",
    ],
)
def test_이미_답한_요청에는_다시_답할_수_없다(first, second):
    # arrange
    approval = make_candidate_approval()
    first(approval, datetime(2026, 12, 9, 21, 0, tzinfo=KST))

    # act / assert
    with pytest.raises(ApprovalClosedError):
        second(approval, datetime(2026, 12, 9, 21, 5, tzinfo=KST))


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        (False, True),
        (True, False),
    ],
    ids=["보내기 전에는 변경 알림을 보낼 수 있다", "보낸 뒤에는 변경 알림을 보내지 않는다"],
)
def test_출발_알림을_보낸_뒤에는_그_장소의_변경_알림을_보내지_않는다(sent, expected):
    # arrange
    reminder = Reminder.schedule(make_approval(kind=ApprovalKind.DEPARTURE))
    if sent:
        reminder.mark_sent()

    # act
    allowed = reminder.allows_change_notice()

    # assert
    assert allowed is expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 11), date(2026, 12, 12)),
        (date(2026, 12, 12), date(2026, 12, 12)),
        (date(2026, 12, 13), date(2026, 12, 12)),
        (date(2026, 12, 14), date(2026, 12, 19)),
    ],
    ids=["금요일은 다가오는 토요일", "토요일은 그날", "일요일은 전날 토요일", "월요일은 다음 토요일"],
)
def test_날짜가_속한_주말은_그_주의_토요일이다(day, expected):
    # act
    weekend = weekend_of(day)

    # assert
    assert weekend == expected


def test_부모가_일정이_있다고_한_주말에는_추천하지_않는다():
    # arrange
    busy_weekends = {date(2026, 12, 12)}

    # act
    busy = check_weekend_recommendation(date(2026, 12, 12), "서울숲", time(11, 0), busy_weekends, [])
    next_weekend = check_weekend_recommendation(date(2026, 12, 19), "서울숲", time(11, 0), busy_weekends, [])

    # assert
    assert busy.allowed is False
    assert "12-12" in busy.reason
    assert next_weekend.allowed is True


@pytest.mark.parametrize(
    ("weekend", "place", "arrival", "expected"),
    [
        (date(2026, 12, 12), "서울숲", time(11, 0), False),
        (date(2026, 12, 12), "서울숲", time(13, 0), True),
        (date(2026, 12, 12), "어린이대공원", time(11, 0), True),
        (date(2026, 12, 19), "서울숲", time(11, 0), True),
    ],
    ids=[
        "같은 주말 같은 장소 같은 시각은 보내지 않는다",
        "같은 주말이라도 시각이 다르면 보낸다",
        "같은 주말 같은 시각이라도 장소가 다르면 보낸다",
        "다음 주말에는 같은 장소와 시각도 보낸다",
    ],
)
def test_같은_주말에_같은_장소와_시각의_추천을_이미_보냈으면_다시_보내지_않는다(weekend, place, arrival, expected):
    # arrange
    sent = [SentRecommendation(weekend=date(2026, 12, 12), place_key=normalize_place_name("서울숲"), arrival=time(11, 0))]

    # act
    verdict = check_weekend_recommendation(weekend, place, arrival, set(), sent)

    # assert
    assert verdict.allowed is expected


@pytest.mark.parametrize(
    ("answer", "candidate_fits", "departure_fits", "alert_fits"),
    [
        (Answer.ADD, True, False, False),
        (Answer.REGISTER, False, True, True),
        (Answer.PASS, True, True, True),
        (Answer.NEVER, True, True, False),
    ],
)
def test_추가는_후보_질문에만_등록은_출발_알림과_일정_알림_질문에_맞고_이번엔_패스는_모든_질문에_다시_보지_않기는_일정_알림을_뺀_질문에_맞는다(
    answer, candidate_fits, departure_fits, alert_fits
):
    # act
    fits_candidate = answer.fits(ApprovalKind.CANDIDATE_ADD)
    fits_departure = answer.fits(ApprovalKind.DEPARTURE)
    fits_alert = answer.fits(ApprovalKind.SCHEDULE_ALERT)

    # assert
    assert fits_candidate is candidate_fits
    assert fits_departure is departure_fits
    assert fits_alert is alert_fits


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (Answer.ADD, True),
        (Answer.REGISTER, True),
        (Answer.PASS, False),
        (Answer.NEVER, False),
    ],
)
def test_추가와_등록은_승인이고_이번엔_패스와_다시_보지_않기는_거절이다(answer, expected):
    # act
    approves = answer.approves

    # assert
    assert approves is expected


VISITED_AT = datetime(2026, 12, 12, 10, 0, tzinfo=KST)


@pytest.mark.parametrize(
    ("status", "check", "now", "expected"),
    [
        (CandidateStatus.ADDED, Candidate.is_recommendable, datetime(2027, 1, 11, 9, 59, tzinfo=KST), False),
        (CandidateStatus.ADDED, Candidate.is_recommendable, datetime(2027, 1, 11, 10, 0, tzinfo=KST), True),
        (CandidateStatus.PROPOSED, Candidate.is_askable, datetime(2027, 1, 11, 9, 59, tzinfo=KST), False),
        (CandidateStatus.PROPOSED, Candidate.is_askable, datetime(2027, 1, 11, 10, 0, tzinfo=KST), True),
    ],
    ids=[
        "다녀온 지 30일이 되기 1분 전에는 추가된 장소를 추천하지 않는다",
        "다녀온 지 30일이 된 시각부터 추가된 장소를 추천한다",
        "다녀온 지 30일이 되기 1분 전에는 제안된 장소를 묻지 않는다",
        "다녀온 지 30일이 된 시각부터 제안된 장소를 묻는다",
    ],
)
def test_다녀온_장소는_다녀온_시각부터_30일_동안_추천_질문하지_않고_그_뒤에는_다시_후보가_된다(
    status, check, now, expected
):
    # arrange
    candidate = make_candidate(status=status)
    candidate.mark_visited(VISITED_AT)

    # act
    result = check(candidate, now)

    # assert
    assert result is expected


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (datetime(2026, 12, 16, 20, 0, tzinfo=KST), datetime(2027, 1, 11, 10, 0, tzinfo=KST)),
        (datetime(2027, 2, 1, 0, 0, tzinfo=KST), datetime(2027, 2, 1, 0, 0, tzinfo=KST)),
    ],
    ids=[
        "패스 기한이 30일보다 이르면 다녀온 지 30일까지 늘린다",
        "패스 기한이 30일보다 늦으면 그 기한을 줄이지 않는다",
    ],
)
def test_다녀온_장소의_패스_기한은_기존_기한과_다녀온_지_30일_중_늦은_쪽이다(existing, expected):
    # arrange
    candidate = make_candidate(status=CandidateStatus.ADDED)
    candidate.pass_until(existing)

    # act
    candidate.mark_visited(VISITED_AT)

    # assert
    assert candidate.passed_until == expected


@pytest.mark.parametrize(
    "check",
    [Candidate.is_recommendable, Candidate.is_askable],
    ids=["30일 뒤에도 추천하지 않는다", "30일 뒤에도 묻지 않는다"],
)
def test_다시_보지_않기_장소는_다녀온_뒤_30일이_지나도_추천과_질문에서_빠진다(check):
    # arrange
    candidate = make_candidate(status=CandidateStatus.ADDED)
    candidate.never_again()
    candidate.mark_visited(VISITED_AT)
    now = datetime(2027, 1, 11, 10, 0, tzinfo=KST)

    # act
    result = check(candidate, now)

    # assert
    assert result is False


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 21, 19, 59, tzinfo=KST), datetime(2026, 12, 21, 20, 0, tzinfo=KST)),
        (datetime(2026, 12, 21, 20, 0, tzinfo=KST), datetime(2026, 12, 22, 7, 30, tzinfo=KST)),
        (datetime(2026, 12, 22, 7, 29, tzinfo=KST), datetime(2026, 12, 22, 7, 30, tzinfo=KST)),
        (datetime(2026, 12, 22, 7, 30, tzinfo=KST), None),
    ],
    ids=[
        "전날 19시 59분이면 전날 20시",
        "전날 20시면 당일 7시 30분",
        "당일 7시 29분이면 당일 7시 30분",
        "당일 7시 30분이면 등록하지 않음",
    ],
)
def test_부모가_시각을_말하지_않은_한_번_알림은_전날_20시_지났으면_당일_7시_30분에_오고_둘_다_지났으면_등록하지_않는다(now, expected):
    # arrange
    due_date = date(2026, 12, 22)

    # act
    notify_at = alert_time(due_date, weekly=False, alert_at=None, now=now)

    # assert
    assert notify_at == expected


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 17, 19, 59, tzinfo=KST), datetime(2026, 12, 17, 20, 0, tzinfo=KST)),
        (datetime(2026, 12, 17, 20, 0, tzinfo=KST), datetime(2026, 12, 24, 20, 0, tzinfo=KST)),
    ],
    ids=["전날 19시 59분이면 이번 주 전날 20시", "전날 20시면 다음 주 전날 20시"],
)
def test_매주_알림은_전날_20시에_오고_이번_주_전날_20시가_지났으면_다음_주_전날_20시부터_시작한다(now, expected):
    # arrange
    due_date = date(2026, 12, 18)

    # act
    notify_at = alert_time(due_date, weekly=True, alert_at=None, now=now)

    # assert
    assert notify_at == expected


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 22, 6, 59, tzinfo=KST), datetime(2026, 12, 22, 7, 0, tzinfo=KST)),
        (datetime(2026, 12, 22, 7, 0, tzinfo=KST), None),
    ],
    ids=["말한 시각 1분 전이면 그 시각", "말한 시각이 되면 등록하지 않음"],
)
def test_부모가_말한_알림_시각이_지나지_않았으면_그_시각을_쓰고_지났으면_등록하지_않는다(now, expected):
    # arrange
    due_date = date(2026, 12, 22)
    alert_at = datetime(2026, 12, 22, 7, 0, tzinfo=KST)

    # act
    notify_at = alert_time(due_date, weekly=False, alert_at=alert_at, now=now)

    # assert
    assert notify_at == expected


ALERT_NOTIFY_AT = datetime(2026, 12, 21, 20, 0, tzinfo=KST)


def make_alert_approval(text="낮잠 이불", due_date=date(2026, 12, 22)):
    return ApprovalRequest.for_alert(
        text, due_date, notify_at=ALERT_NOTIFY_AT, now=datetime(2026, 12, 14, 10, 0, tzinfo=KST)
    )


@pytest.mark.parametrize(
    ("approved", "due_date"),
    [
        (False, date(2026, 12, 22)),
        (True, date(2026, 12, 23)),
    ],
    ids=["대기 중인 요청으로는 등록할 수 없다", "보내는 날짜가 다른 승인으로는 등록할 수 없다"],
)
def test_일정_알림은_같은_내용과_같은_보내는_날짜로_승인된_요청이_없으면_등록되지_않는다(approved, due_date):
    # arrange
    approval = make_alert_approval()
    if approved:
        approval.approve(datetime(2026, 12, 14, 10, 5, tzinfo=KST))

    # act / assert
    with pytest.raises(NotApprovedError):
        Alert.schedule(approval, "낮잠 이불", due_date, weekly=False)


def test_일정_알림은_같은_내용과_같은_보내는_날짜로_승인된_요청이_있으면_등록되고_알림_시각은_승인_만료_시각이다():
    # arrange
    approval = make_alert_approval()
    approval.approve(datetime(2026, 12, 14, 10, 5, tzinfo=KST))
    approval.id = 7

    # act
    alert = Alert.schedule(approval, "낮잠 이불", date(2026, 12, 22), weekly=False)

    # assert
    assert alert.notify_at == approval.expires_at
    assert alert.approval_id == approval.id


def test_일정_알림_질문은_알림_시각_전에는_답할_수_있다():
    # arrange
    approval = make_alert_approval()

    # act
    approval.approve(datetime(2026, 12, 21, 19, 59, tzinfo=KST))

    # assert
    assert approval.status == ApprovalStatus.APPROVED


def test_일정_알림_질문은_알림_시각부터는_지난_요청이다():
    # arrange
    approval = make_alert_approval()

    # act / assert
    with pytest.raises(ApprovalExpiredError):
        approval.approve(datetime(2026, 12, 21, 20, 0, tzinfo=KST))


@pytest.mark.parametrize(
    ("date_a", "date_b", "same"),
    [
        (date(2026, 12, 22), date(2026, 12, 22), True),
        (date(2026, 12, 22), date(2026, 12, 23), False),
    ],
    ids=["공백만 다르고 같은 날짜면 같은 키", "보내는 날짜가 다르면 다른 키"],
)
def test_공백만_다른_내용은_같은_알림_키이고_보내는_날짜가_다르면_다른_키다(date_a, date_b, same):
    # act
    key_a = alert_key("낮잠 이불", date_a)
    key_b = alert_key("낮잠이불", date_b)

    # assert
    assert (key_a == key_b) is same


def make_alert(weekly, notify_at=datetime(2026, 12, 17, 20, 0, tzinfo=KST)):
    return Alert(text="낮잠 이불", due_date=notify_at.date(), notify_at=notify_at, weekly=weekly, approval_id=1)


def test_한_번_알림은_보내면_끝난다():
    # arrange
    alert = make_alert(weekly=False, notify_at=datetime(2026, 12, 21, 20, 0, tzinfo=KST))

    # act
    alert.fire(datetime(2026, 12, 21, 20, 0, tzinfo=KST))

    # assert
    assert alert.status == AlertStatus.SENT


@pytest.mark.parametrize(
    ("now", "expected", "due_date"),
    [
        (datetime(2026, 12, 17, 20, 0, tzinfo=KST), datetime(2026, 12, 24, 20, 0, tzinfo=KST), date(2026, 12, 25)),
        (datetime(2026, 12, 31, 21, 0, tzinfo=KST), datetime(2027, 1, 7, 20, 0, tzinfo=KST), date(2027, 1, 8)),
    ],
    ids=["제때 보내면 다음 주 같은 시각", "여러 주를 놓쳤으면 지금 뒤의 가장 가까운 주"],
)
def test_매주_알림은_보내면_알림_시각과_보내는_날이_지금_뒤의_가장_가까운_주로_함께_넘어간다(now, expected, due_date):
    # arrange
    alert = make_alert(weekly=True)
    alert.due_date = date(2026, 12, 18)

    # act
    alert.fire(now)

    # assert
    assert alert.notify_at == expected
    assert alert.due_date == due_date
    assert alert.status == AlertStatus.SCHEDULED


def test_멈춘_알림은_멈춤이_된다():
    # arrange
    alert = make_alert(weekly=True)

    # act
    alert.stop()

    # assert
    assert alert.status == AlertStatus.STOPPED
