import sqlite3
import threading
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from airang.domain import (
    Alert,
    AlertStatus,
    ApprovalKind,
    ApprovalRequest,
    ApprovalStatus,
    Candidate,
    CandidateStatus,
    Child,
    FamilyProfile,
    Reminder,
    ReminderStatus,
    Schedule,
    SentRecommendation,
    alert_key,
    normalize_place_name,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    chat_id INTEGER NOT NULL, region TEXT NOT NULL, has_car INTEGER NOT NULL, preference TEXT
);
CREATE TABLE IF NOT EXISTS children (birth_year INTEGER NOT NULL, birth_month INTEGER NOT NULL, name TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS schedule (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    search_weekday INTEGER NOT NULL, search_time TEXT NOT NULL,
    recommend_weekday INTEGER NOT NULL, recommend_time TEXT NOT NULL,
    notifications_on INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    key TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
    status TEXT NOT NULL, passed_until TEXT, exclude_reason TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, target TEXT NOT NULL,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, place_key TEXT NOT NULL,
    departure_at TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS busy_weekends (weekend TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS scheduled_runs (kind TEXT PRIMARY KEY, ran_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sent_recommendations (weekend TEXT NOT NULL, place_key TEXT NOT NULL, arrival TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paused_calls (
    approval_id INTEGER PRIMARY KEY, thread_id TEXT NOT NULL, interrupt_id TEXT NOT NULL,
    place_name TEXT NOT NULL, message TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due_date TEXT NOT NULL,
    notify_at TEXT NOT NULL, weekly INTEGER NOT NULL, approval_id INTEGER NOT NULL, status TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class PausedCall:
    approval_id: int
    thread_id: str
    interrupt_id: str
    place_name: str
    message: str


class Store:
    def __init__(self, path: Path | str):
        self._path = path
        self._local = threading.local()
        self._conn.executescript(SCHEMA)
        # 아이 이름 칸이 생기기 전에 만든 저장소에도 칸을 더한다
        columns = [it["name"] for it in self._conn.execute("PRAGMA table_info(children)")]
        if "name" not in columns:
            self._conn.execute("ALTER TABLE children ADD COLUMN name TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    def propose(self, name: str, source: str) -> Candidate:
        existing = self.get_candidate(name)
        if existing is not None:
            # 같은 장소는 후보 하나. 다시 보지 않기면 NeverAgainError가 그대로 올라간다
            existing.propose_again()
            self.save_candidate(existing)
            return existing
        candidate = Candidate(name=name, source=source)
        self.save_candidate(candidate)
        return candidate

    def save_candidate(self, candidate: Candidate) -> None:
        self._conn.execute(
            "INSERT INTO candidates (key, name, source, status, passed_until, exclude_reason) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET status = excluded.status, "
            "passed_until = excluded.passed_until, exclude_reason = excluded.exclude_reason",
            (
                candidate.key, candidate.name, candidate.source, candidate.status.value,
                candidate.passed_until.isoformat() if candidate.passed_until else None,
                candidate.exclude_reason,
            ),
        )
        self._conn.commit()

    def get_candidate(self, name: str) -> Candidate | None:
        row = self._conn.execute(
            "SELECT * FROM candidates WHERE key = ?", (normalize_place_name(name),)
        ).fetchone()
        return self._to_candidate(row) if row else None

    def list_recommendable(self, now: datetime) -> list[Candidate]:
        return [it for it in self._all_candidates() if it.is_recommendable(now)]

    def list_askable(self, now: datetime) -> list[Candidate]:
        return [it for it in self._all_candidates() if it.is_askable(now)]

    def save_approval(self, approval: ApprovalRequest) -> None:
        values = (
            approval.kind.value, approval.target, approval.created_at.isoformat(),
            approval.expires_at.isoformat(), approval.status.value,
        )
        if approval.id is None:
            cursor = self._conn.execute(
                "INSERT INTO approvals (kind, target, created_at, expires_at, status) VALUES (?, ?, ?, ?, ?)",
                values,
            )
            approval.id = cursor.lastrowid
        else:
            self._conn.execute(
                "UPDATE approvals SET kind = ?, target = ?, created_at = ?, expires_at = ?, status = ? WHERE id = ?",
                (*values, approval.id),
            )
        self._conn.commit()

    def save_paused_call(self, call: PausedCall) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO paused_calls (approval_id, thread_id, interrupt_id, place_name, message) "
            "VALUES (?, ?, ?, ?, ?)",
            (call.approval_id, call.thread_id, call.interrupt_id, call.place_name, call.message),
        )
        self._conn.commit()

    def get_paused_call(self, approval_id: int) -> PausedCall | None:
        row = self._conn.execute("SELECT * FROM paused_calls WHERE approval_id = ?", (approval_id,)).fetchone()
        return self._to_paused_call(row) if row else None

    def get_paused_call_by_interrupt(self, interrupt_id: str) -> PausedCall | None:
        row = self._conn.execute("SELECT * FROM paused_calls WHERE interrupt_id = ?", (interrupt_id,)).fetchone()
        return self._to_paused_call(row) if row else None

    def list_open_questions(self, now: datetime) -> list[tuple[ApprovalRequest, PausedCall]]:
        rows = self._conn.execute(
            "SELECT a.*, p.* FROM approvals a JOIN paused_calls p ON p.approval_id = a.id ORDER BY a.id"
        ).fetchall()
        pairs = [(self._to_approval(it), self._to_paused_call(it)) for it in rows]
        return [(approval, call) for approval, call in pairs if approval.is_pending(now)]

    def has_pending_question(self, name: str, now: datetime,
                             kind: ApprovalKind = ApprovalKind.CANDIDATE_ADD) -> bool:
        target = name if kind == ApprovalKind.SCHEDULE_ALERT else normalize_place_name(name)
        rows = self._conn.execute(
            "SELECT * FROM approvals WHERE kind = ? AND target = ? AND status = ?",
            (kind.value, target, ApprovalStatus.PENDING.value),
        ).fetchall()
        approvals = [self._to_approval(it) for it in rows]
        return any(it.is_pending(now) for it in approvals)

    def save_alert(self, alert: Alert) -> None:
        values = (alert.text, alert.due_date.isoformat(), alert.notify_at.isoformat(), int(alert.weekly),
                  alert.approval_id, alert.status.value)
        if alert.id is None:
            cursor = self._conn.execute(
                "INSERT INTO alerts (text, due_date, notify_at, weekly, approval_id, status) "
                "VALUES (?, ?, ?, ?, ?, ?)", values)
            alert.id = cursor.lastrowid
        else:
            self._conn.execute(
                "UPDATE alerts SET text = ?, due_date = ?, notify_at = ?, weekly = ?, approval_id = ?, status = ? "
                "WHERE id = ?", (*values, alert.id))
        self._conn.commit()

    def list_scheduled_alerts(self) -> list[Alert]:
        rows = self._conn.execute(
            "SELECT * FROM alerts WHERE status = ? ORDER BY notify_at, id", (AlertStatus.SCHEDULED.value,)
        ).fetchall()
        return [self._to_alert(it) for it in rows]

    def has_alert_for_approval(self, approval_id: int) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM alerts WHERE approval_id = ?", (approval_id,)).fetchone() is not None

    def has_reminder_for_approval(self, approval: ApprovalRequest) -> bool:
        return any(it.place_key == approval.target and it.departure_at == approval.expires_at
                   for it in self.list_scheduled_reminders())

    def has_scheduled_alert(self, key: str) -> bool:
        return any(alert_key(it.text, it.due_date) == key for it in self.list_scheduled_alerts())

    def find_approved(self, kind: ApprovalKind, target: str) -> ApprovalRequest | None:
        row = self._conn.execute(
            "SELECT * FROM approvals WHERE kind = ? AND target = ? AND status = ? ORDER BY id DESC LIMIT 1",
            (kind.value, target, ApprovalStatus.APPROVED.value),
        ).fetchone()
        return self._to_approval(row) if row else None

    def save_profile(self, profile: FamilyProfile) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO profile (id, chat_id, region, has_car, preference) VALUES (1, ?, ?, ?, ?)",
            (profile.chat_id, profile.region, int(profile.has_car), profile.preference),
        )
        self._conn.execute("DELETE FROM children")
        self._conn.executemany(
            "INSERT INTO children (birth_year, birth_month, name) VALUES (?, ?, ?)",
            [(it.birth_year, it.birth_month, it.name) for it in profile.children],
        )
        self._conn.commit()

    def get_profile(self) -> FamilyProfile | None:
        row = self._conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        if row is None:
            return None
        children = self._conn.execute("SELECT * FROM children ORDER BY rowid").fetchall()
        return FamilyProfile(
            chat_id=row["chat_id"],
            children=tuple(Child(birth_year=it["birth_year"], birth_month=it["birth_month"], name=it["name"]) for it in children),
            region=row["region"],
            has_car=bool(row["has_car"]),
            preference=row["preference"],
        )

    def save_schedule(self, schedule: Schedule) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO schedule "
            "(id, search_weekday, search_time, recommend_weekday, recommend_time, notifications_on) "
            "VALUES (1, ?, ?, ?, ?, ?)",
            (
                schedule.search_weekday, schedule.search_time.isoformat(),
                schedule.recommend_weekday, schedule.recommend_time.isoformat(),
                int(schedule.notifications_on),
            ),
        )
        self._conn.commit()

    def get_schedule(self) -> Schedule:
        row = self._conn.execute("SELECT * FROM schedule WHERE id = 1").fetchone()
        if row is None:
            return Schedule()
        return Schedule(
            search_weekday=row["search_weekday"],
            search_time=time.fromisoformat(row["search_time"]),
            recommend_weekday=row["recommend_weekday"],
            recommend_time=time.fromisoformat(row["recommend_time"]),
            notifications_on=bool(row["notifications_on"]),
        )

    def get_last_run(self, kind: str) -> datetime | None:
        row = self._conn.execute("SELECT ran_at FROM scheduled_runs WHERE kind = ?", (kind,)).fetchone()
        return datetime.fromisoformat(row["ran_at"]) if row else None

    def save_last_run(self, kind: str, at: datetime) -> None:
        self._conn.execute("INSERT OR REPLACE INTO scheduled_runs (kind, ran_at) VALUES (?, ?)", (kind, at.isoformat()))
        self._conn.commit()

    def get_approval(self, approval_id: int) -> ApprovalRequest | None:
        row = self._conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
        return self._to_approval(row) if row else None

    def save_reminder(self, reminder: Reminder) -> None:
        values = (reminder.place_key, reminder.departure_at.isoformat(), reminder.status.value)
        if reminder.id is None:
            cursor = self._conn.execute(
                "INSERT INTO reminders (place_key, departure_at, status) VALUES (?, ?, ?)", values
            )
            reminder.id = cursor.lastrowid
        else:
            self._conn.execute(
                "UPDATE reminders SET place_key = ?, departure_at = ?, status = ? WHERE id = ?",
                (*values, reminder.id),
            )
        self._conn.commit()

    def list_scheduled_reminders(self) -> list[Reminder]:
        rows = self._conn.execute(
            "SELECT * FROM reminders WHERE status = ? ORDER BY id", (ReminderStatus.SCHEDULED.value,)
        ).fetchall()
        return [
            Reminder(
                place_key=it["place_key"],
                departure_at=datetime.fromisoformat(it["departure_at"]),
                status=ReminderStatus(it["status"]),
                id=it["id"],
            )
            for it in rows
        ]

    def add_memory(self, text: str, now: datetime) -> None:
        self._conn.execute("INSERT INTO memories (text, created_at) VALUES (?, ?)", (text, now.isoformat()))
        self._conn.commit()

    def list_memories(self) -> list[str]:
        rows = self._conn.execute("SELECT text FROM memories ORDER BY id").fetchall()
        return [it["text"] for it in rows]

    def mark_weekend_busy(self, weekend: date) -> None:
        self._conn.execute("INSERT OR IGNORE INTO busy_weekends (weekend) VALUES (?)", (weekend.isoformat(),))
        self._conn.commit()

    def busy_weekends(self) -> set[date]:
        rows = self._conn.execute("SELECT weekend FROM busy_weekends").fetchall()
        return {date.fromisoformat(it["weekend"]) for it in rows}

    def record_recommendation(self, sent: SentRecommendation) -> None:
        self._conn.execute(
            "INSERT INTO sent_recommendations (weekend, place_key, arrival) VALUES (?, ?, ?)",
            (sent.weekend.isoformat(), sent.place_key, sent.arrival.isoformat()),
        )
        self._conn.commit()

    def sent_recommendations(self, weekend: date) -> list[SentRecommendation]:
        rows = self._conn.execute(
            "SELECT * FROM sent_recommendations WHERE weekend = ? ORDER BY rowid", (weekend.isoformat(),)
        ).fetchall()
        return [
            SentRecommendation(
                weekend=date.fromisoformat(it["weekend"]),
                place_key=it["place_key"],
                arrival=time.fromisoformat(it["arrival"]),
            )
            for it in rows
        ]

    def _all_candidates(self) -> list[Candidate]:
        rows = self._conn.execute("SELECT * FROM candidates").fetchall()
        return [self._to_candidate(it) for it in rows]

    def _to_candidate(self, row: sqlite3.Row) -> Candidate:
        return Candidate(
            name=row["name"],
            source=row["source"],
            status=CandidateStatus(row["status"]),
            passed_until=datetime.fromisoformat(row["passed_until"]) if row["passed_until"] else None,
            exclude_reason=row["exclude_reason"],
        )

    def _to_approval(self, row: sqlite3.Row) -> ApprovalRequest:
        return ApprovalRequest(
            kind=ApprovalKind(row["kind"]),
            target=row["target"],
            created_at=datetime.fromisoformat(row["created_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
            status=ApprovalStatus(row["status"]),
            id=row["id"],
        )

    def _to_paused_call(self, row: sqlite3.Row) -> PausedCall:
        return PausedCall(
            approval_id=row["approval_id"],
            thread_id=row["thread_id"],
            interrupt_id=row["interrupt_id"],
            place_name=row["place_name"],
            message=row["message"],
        )

    def _to_alert(self, row: sqlite3.Row) -> Alert:
        return Alert(
            text=row["text"],
            due_date=date.fromisoformat(row["due_date"]),
            notify_at=datetime.fromisoformat(row["notify_at"]),
            weekly=bool(row["weekly"]),
            approval_id=row["approval_id"],
            status=AlertStatus(row["status"]),
            id=row["id"],
        )

    @property
    def _conn(self) -> sqlite3.Connection:
        # 비서는 도구 여러 개를 스레드에서 함께 실행한다. 연결 하나를 나눠 쓰면 읽기가 서로 섞여 빈 결과가 나온다
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._path)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn
