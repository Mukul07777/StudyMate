"""Traction, the way an investor or a judge asks for it: are real students coming back, and is it growing by itself?

Read-only and counted on real students only (services/real_students: no demo, test, mentor or switched-off accounts).
A student is "active" on a day they studied with focus (StudyDay heartbeats) or did something that leaves a record:
checked their working, answered a question, asked a doubt or submitted a mock test. Opening the app is not enough.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models._util import utcnow
from app.models.classroom import ClassMember, Classroom
from app.models.doubt import Doubt
from app.models.mock import MockTest
from app.models.quiz_attempt import QuizAttempt
from app.models.study_day import StudyDay
from app.models.user import User
from app.models.working import WorkingCheck
from app.services import working
from app.services.real_students import real_students

WEEKS = 8            # the weekly series
RETAIN = (1, 4)      # week-1 and week-4 retention: active again 7-13 / 28-34 days after signing up
COHORT_DAYS = 90     # retention is measured on students who signed up in the last 90 days
PAYING = ("pro", "team")
BIG_CLASS = 5        # a class with this many students is a teacher really using StudyMate with a batch


def _as_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])  # SQLite's date() is text


def active_days(db: Session, ids: set[int], since: date) -> dict[int, set[date]]:
    """Student -> the days they were active since ``since`` (see the module note for what counts)."""
    out: dict[int, set[date]] = defaultdict(set)
    if not ids:
        return out
    start = datetime.combine(since, time())
    sources = (  # (student, the day as stored, the filter that keeps it to the window and to real activity)
        (StudyDay.user_id, StudyDay.day, (StudyDay.day >= since, StudyDay.minutes > 0)),
        (WorkingCheck.user_id, func.date(WorkingCheck.created_at), (WorkingCheck.created_at >= start,)),
        (QuizAttempt.user_id, func.date(QuizAttempt.attempted_at), (QuizAttempt.attempted_at >= start,)),
        (Doubt.user_id, func.date(Doubt.created_at), (Doubt.created_at >= start,)),
        (MockTest.user_id, func.date(MockTest.submitted_at), (MockTest.submitted_at >= start, MockTest.status == "submitted")),
    )
    for uid_col, day_col, where in sources:
        q = select(uid_col, day_col).distinct().where(uid_col.in_(ids), *where)
        for uid, day in db.execute(q):
            d = _as_date(day)
            if d is not None:
                out[uid].add(d)
    return out


def _rate(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def summary(db: Session) -> dict[str, Any]:
    now = utcnow()
    today = now.date()
    students = real_students(db)
    ids = {u.id for u in students}
    joined = {u.id: _as_date(u.created_at) for u in students}
    first_day = today - timedelta(days=max(7 * WEEKS, COHORT_DAYS + 35))
    days = active_days(db, ids, first_day)

    # ---- weekly series: rolling 7-day windows ending today, oldest first
    checks = defaultdict(int)
    for uid, d in db.execute(select(WorkingCheck.user_id, func.date(WorkingCheck.created_at))
                             .where(WorkingCheck.user_id.in_(ids or [-1]), WorkingCheck.created_at >= datetime.combine(first_day, time()))):
        checks[_as_date(d)] += 1
    weeks = []
    for w in range(WEEKS - 1, -1, -1):
        end = today - timedelta(days=7 * w)
        start = end - timedelta(days=6)
        active = sum(1 for ds in days.values() if any(start <= d <= end for d in ds))
        new = sum(1 for j in joined.values() if j and start <= j <= end)
        n_checks = sum(n for d, n in checks.items() if d and start <= d <= end)
        weeks.append({"week_ending": end.isoformat(), "active": active, "new": new, "checks": n_checks,
                      "checks_per_active": round(n_checks / active, 1) if active else None})

    # ---- retention by signup cohort: of students old enough to be measured, who came back in week N?
    retention = {}
    for n in RETAIN:
        lo, hi = 7 * n, 7 * n + 6
        cohort = [uid for uid, j in joined.items() if j and today - timedelta(days=COHORT_DAYS) <= j <= today - timedelta(days=hi)]
        back = sum(1 for uid in cohort if any(lo <= (d - joined[uid]).days <= hi for d in days.get(uid, ())))
        retention[f"week{n}"] = {"cohort": len(cohort), "returned": back, "rate": _rate(back, len(cohort))}

    # ---- stickiness: on an average day of the last week, what share of that week's actives were in?
    last7 = [today - timedelta(days=i) for i in range(7)]
    wau = sum(1 for ds in days.values() if any(d in ds for d in last7))
    dau_avg = sum(sum(1 for ds in days.values() if d in ds) for d in last7) / 7
    month = now - timedelta(days=30)

    # ---- growth that brings itself: invite links and teachers' classes
    invited = [u for u in students if u.referred_by]
    members = db.execute(select(ClassMember.class_id, ClassMember.user_id, ClassMember.joined_at)
                         .where(ClassMember.user_id.in_(ids or [-1]))).all()
    per_class = defaultdict(int)
    for cid, _, _ in members:
        per_class[cid] += 1
    teachers = db.scalar(select(func.count(func.distinct(Classroom.owner_id))).where(Classroom.id.in_(list(per_class) or [-1]))) or 0

    checkers = {uid for uid, in db.execute(select(WorkingCheck.user_id).distinct().where(WorkingCheck.user_id.in_(ids or [-1])))}
    return {
        "students": len(students),
        "paying": sum(1 for u in students if (u.plan or "free") in PAYING),
        "weeks": weeks,
        "retention": retention,
        "stickiness": _rate(round(dau_avg * 100), wau * 100) if wau else None,  # average DAU / WAU, %
        "growth": {
            "invited": len(invited),
            "invited_30d": sum(1 for u in invited if u.created_at and u.created_at >= month),
            "inviters": len({u.referred_by for u in invited}),
            "class_joins": len(members),
            "class_joins_30d": sum(1 for _, _, at in members if at and at >= month),
            "classes": len(per_class),
            "big_classes": sum(1 for n in per_class.values() if n >= BIG_CLASS),
            "teachers": int(teachers),
        },
        "checks": {"total": int(db.scalar(select(func.count(WorkingCheck.id)).where(WorkingCheck.user_id.in_(ids or [-1]))) or 0),
                   "students": len(checkers), **working.agreement(db, ids)},
    }
