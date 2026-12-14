from dataclasses import dataclass

from airang.domain import Answer, ApprovalKind


@dataclass(frozen=True)
class Question:
    approval_id: int
    kind: ApprovalKind
    place_name: str
    message: str
    source: str | None = None


@dataclass(frozen=True)
class QuestionList:
    kind: ApprovalKind
    many: bool
    yes: Answer
    questions: tuple[Question, ...]

    def answers(self, chosen: list[Question]) -> list[tuple[Question, Answer]]:
        return [(it, self.yes if it in chosen else Answer.PASS) for it in self.questions]


# 같은 종류 질문이 둘 이상이면 목록으로 묻는다: (종류, 여러 곳 고르기, 고른 곳의 답)
LIST_KINDS = ((ApprovalKind.CANDIDATE_ADD, True, Answer.ADD), (ApprovalKind.DEPARTURE, False, Answer.REGISTER))


def group_questions(questions: list[Question]) -> tuple[list[QuestionList], list[Question]]:
    lists = []
    rest = list(questions)
    for kind, many, yes in LIST_KINDS:
        same = tuple(it for it in questions if it.kind == kind)
        if len(same) < 2:
            continue
        lists.append(QuestionList(kind, many, yes, same))
        rest = [it for it in rest if it.kind != kind]
    return lists, rest
