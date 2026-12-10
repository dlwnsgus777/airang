from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from airang.domain import (KST, Candidate, FamilyProfile, check_weekend_recommendation, normalize_place_name,
                           weekend_of)
from airang.tools.crowd import CrowdResult, CrowdStatus

ACCEPTED = {CrowdStatus.FORECAST, CrowdStatus.CURRENT_NO_FORECAST, CrowdStatus.CURRENT_BEFORE_FORECAST}
PROFILE_QUESTION = "먼저 아이 나이와 사는 곳을 알려 주세요."


class Action(StrEnum):
    RECOMMEND = "추천"
    HOLD = "보류"
    SILENT = "침묵"
    ASK = "질문"
    ANSWER = "답변"


class Evidence(BaseModel):
    place: str = Field(description="근거가 된 장소 이름")
    crowd_level: str | None = Field(None, description="혼잡도 도구가 돌려준 도착 시각 혼잡도 단계. 도구 결과가 없으면 비운다")
    blog_link: str | None = Field(None, description="근거로 쓴 블로그 글 링크")


class Judgement(BaseModel):
    action: Action = Field(description="추천, 보류, 침묵, 질문, 답변 중 하나")
    reason: str = Field(description="이 행동을 고른 이유")
    message: str = Field(description="부모에게 보낼 문장. 침묵이면 빈 문자열")
    place: str | None = Field(None, description="추천하는 장소 이름")
    arrival_at: str | None = Field(None, description="추천하는 도착 시각, YYYY-MM-DD HH:MM 서울 시각")
    evidence: list[Evidence] = Field(default_factory=list)


@dataclass(frozen=True)
class Correction:
    rule: str
    detail: str


@dataclass(frozen=True)
class ReviewContext:
    now: datetime
    profile: FamilyProfile | None
    candidate: Candidate | None
    crowd_results: tuple[CrowdResult, ...]
    busy_weekends: set[date]
    sent: list


def review_judgement(judgement: Judgement, context: ReviewContext) -> tuple[Judgement, tuple[Correction, ...]]:
    if judgement.action == Action.RECOMMEND:
        stopped = _check_recommendation(judgement, context)
        if stopped is not None:
            return stopped
    return _check_crowd_evidence(judgement, context.crowd_results)


def _check_recommendation(judgement, context):
    if context.profile is None:
        return (judgement.model_copy(update={"action": Action.ASK, "message": PROFILE_QUESTION}),
                (Correction("프로필 없음", "가족 프로필이 없어 추천을 질문으로 바꿨습니다."),))
    try:
        arrival = datetime.strptime(judgement.arrival_at or "", "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except ValueError:
        arrival = None
    if not judgement.place or arrival is None:
        return (judgement.model_copy(update={"action": Action.HOLD, "message": ""}),
                (Correction("추천 정보 부족", "추천에 장소나 도착 시각이 없어 보류로 바꿨습니다."),))
    if context.candidate is not None and not context.candidate.is_recommendable(context.now):
        return _silence(judgement, "추천할 수 없는 후보", f"{judgement.place}은 거절된 후보입니다.")
    verdict = check_weekend_recommendation(weekend_of(arrival.date()), judgement.place, arrival.time(),
                                           context.busy_weekends, context.sent)
    if not verdict.allowed:
        return _silence(judgement, "침묵 조건", verdict.reason)
    return None


def _silence(judgement, rule, detail):
    return judgement.model_copy(update={"action": Action.SILENT, "message": ""}), (Correction(rule, detail),)


def _check_crowd_evidence(judgement, results):
    levels = {}
    for it in results:
        if it.status in ACCEPTED:
            for name in (it.place_name, it.official_name):
                if name:
                    levels[normalize_place_name(name)] = it.level
    evidence, notes, corrections = [], [], []
    for it in judgement.evidence:
        actual = levels.get(normalize_place_name(it.place))
        if it.crowd_level is not None and actual is None:
            evidence.append(it.model_copy(update={"crowd_level": None}))
            notes.append(f"{it.place}은 혼잡도 정보가 없어요.")
            corrections.append(Correction("혼잡도 근거 없음", f"{it.place}: 이번 실행에서 받은 혼잡도가 없어 근거에서 뺐습니다."))
        elif it.crowd_level is not None and it.crowd_level != actual:
            evidence.append(it.model_copy(update={"crowd_level": actual}))
            corrections.append(Correction("혼잡도 단계 다름", f"{it.place}: {it.crowd_level} → {actual}"))
        else:
            evidence.append(it)
    if not corrections:
        return judgement, ()
    message = " ".join([judgement.message, *notes]).strip()
    return judgement.model_copy(update={"evidence": evidence, "message": message}), tuple(corrections)
