"""The Bridge Report: one page a college or coaching centre can file, built from what a class actually did on StudyMate.

Colleges in India must show how they find students who need support after admission, what they ran for them, and what
changed (NAAC metric 2.2.1, "catering to student diversity"; the first-year bridge courses AICTE asks for). Most do
it by hand from Class 12 marks. This report does it from each student's own diagnosed work: how learners were
identified, who needs support and why, what was delivered (root-cause lessons), what moved (the stuck topic re-tested
after the fix), where the class's gaps start, and whether the class loses marks to carelessness or to gaps in ideas.

Every figure is counted from records, never estimated, and every rule used to group students is printed with it.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models._util import utcnow
from app.models.classroom import Classroom
from app.models.gap import GapTrace
from app.models.user import User
from app.models.working import WorkingCheck
from app.services import gaps, progress, working

WINDOW_DAYS = 30
SUPPORT_WEAK = 3     # open weak chapters that, on their own, put a student in "needs support"
SUPPORT_GAPS = 3     # gaps in an idea in their checked working over the window, likewise
ADVANCED_ACCURACY = 80

CRITERIA = {
    "needs_support": f"an open root gap (an earlier-class idea found missing and not yet fixed), or {SUPPORT_WEAK}+ open weak "
                     f"chapters, or {SUPPORT_GAPS}+ gaps in an idea in their checked working in the last {WINDOW_DAYS} days",
    "advanced": f"no open weak chapter or root gap, and {ADVANCED_ACCURACY}%+ right on practice questions this week",
    "on_track": "everyone else",
}
METHOD = [
    "Handwritten working checked step by step: the first wrong step, and whether it was a careless slip or a gap in an idea.",
    "Results of tests taken anywhere (uploaded) and on StudyMate, placed chapter by chapter: chapters with marks lost and not yet won back.",
    "Root-cause traces: a short diagnostic down the chain of earlier-class ideas a chapter rests on, ending at the missing one.",
]


def _level(weak: int, open_roots: int, gaps_n: int, accuracy: int | None) -> str:
    if open_roots or weak >= SUPPORT_WEAK or gaps_n >= SUPPORT_GAPS:
        return "needs_support"
    if not weak and accuracy is not None and accuracy >= ADVANCED_ACCURACY:
        return "advanced"
    return "on_track"


def bridge(db: Session, room: Classroom, students: list[User]) -> dict[str, Any]:
    ids = [s.id for s in students]
    since = utcnow() - timedelta(days=WINDOW_DAYS)
    seen = progress.summaries(db, students)
    traces: dict[int, dict[str, int]] = defaultdict(lambda: {"found": 0, "fixed": 0})
    if ids:
        for uid, status, n in db.execute(select(GapTrace.user_id, GapTrace.status, func.count(GapTrace.id))
                                         .where(GapTrace.user_id.in_(ids), GapTrace.status.in_(("found", "fixed")))
                                         .group_by(GapTrace.user_id, GapTrace.status)):
            traces[uid][status] = int(n)
    marks: dict[int, dict[str, int]] = defaultdict(lambda: {"slips": 0, "gaps": 0})
    if ids:
        for uid, verdict, error in db.execute(select(WorkingCheck.user_id, WorkingCheck.verdict, WorkingCheck.error_type)
                                              .where(WorkingCheck.user_id.in_(ids), WorkingCheck.created_at >= since)):
            if verdict != "right" and error and error != "incomplete":
                marks[uid]["slips" if error in working.CARELESS else "gaps"] += 1
    rows = []
    for s in students:
        p = seen.get(s.id) or {}
        level = _level(p.get("weak_count", 0), traces[s.id]["found"], marks[s.id]["gaps"], p.get("accuracy_week"))
        rows.append({"name": s.full_name, "level": level, "weak_count": p.get("weak_count", 0),
                     "weak": [w["chapter"] for w in p.get("weak", [])[:3]], "open_roots": traces[s.id]["found"],
                     "roots_fixed": traces[s.id]["fixed"], "slips": marks[s.id]["slips"], "gaps": marks[s.id]["gaps"],
                     "syllabus_percent": (p.get("syllabus") or {}).get("percent"), "accuracy_week": p.get("accuracy_week"),
                     "week_minutes": p.get("week_minutes", 0)})
    order = {"needs_support": 0, "on_track": 1, "advanced": 2}
    rows.sort(key=lambda r: (order[r["level"]], -r["open_roots"], -r["weak_count"], r["name"].lower()))
    proof = gaps.proof(db, only=set(ids)) if ids else gaps.summarize([], 0, 0, 0.0)
    levels = {k: sum(1 for r in rows if r["level"] == k) for k in order}
    return {
        "class": {"id": room.id, "name": room.name}, "generated_at": utcnow().isoformat() + "Z", "window_days": WINDOW_DAYS,
        "students_total": len(rows), "method": METHOD, "criteria": CRITERIA, "levels": levels,
        "programme": {"traces": proof["traces"], "with_root": proof["with_root"], "lessons": proof["lessons"], "fixed": proof["fixed"],
                      "median_minutes_to_fix": proof["median_minutes_to_fix"], "students_traced": proof["students"]},
        "outcomes": {"retest_pairs": proof["retest_pairs"], "before": proof["retest_before"], "after": proof["retest_after"],
                     "recheck_pass": proof["recheck_pass"]},
        "roots": gaps.batch_roots(db, ids), "mistakes": working.class_split(db, ids), "students": rows,
    }
