"""Checking mentors properly, all done by StudyMate itself (the fake-mentor lesson: one photo of a rank card was the only
check, it was photoshopped, and every proof was deleted after approval, so no other mentor could be audited).

Before a mentor is listed:
- the proof file is reviewed and its fingerprint (SHA-256) kept when the file is deleted;
- a StudyMate reviewer meets them on a short live video call: their face against their ID (identity), their age (18+, for
  anyone paid by StudyMate) and their rank against the official result (or their DigiLocker scorecard);
- optionally, a code sent to their college email proves they study there now (only a student of that college has
  that inbox).
After: payouts wait MENTOR_PAYOUT_HOLD_DAYS and go only to mentors checked 18+, a new mentor takes a few calls a day,
the admin sees warning flags (the same phone on two mentors, a sudden jump in calls, a check that is due again), and
the student's card says exactly what was checked and when."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models._util import utcnow
from app.models.mentor import MentorCall, MentorCheck, MentorProfile
from app.services import mailer, storage

# What a reviewer checks on the video call: all three are needed to approve.
REVIEW_CHECKS = ("identity", "age", "rank")
KINDS = {
    "identity": "Identity checked on a live video call",
    "age": "Checked 18 or older",
    "rank": "Rank checked against the official result",
    "college_email": "College email confirmed",
    "document": "Proof document reviewed",
}

# A college's own email: Indian colleges use .ac.in, .edu.in or .edu (IITs, NITs, AIIMS, IIITs, most universities).
ACADEMIC = re.compile(r"^[\w.+-]+@(?:[\w-]+\.)+(?:ac\.in|edu\.in|edu|res\.in|ernet\.in)$", re.I)
CODE_MINUTES, CODE_TRIES, RESEND_AFTER_S = 15, 5, 30


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def record(db: Session, mentor_id: int, kind: str, passed: bool, by: str, note: str = "", proof_hash: str | None = None) -> MentorCheck:
    check = MentorCheck(mentor_id=mentor_id, kind=kind, passed=passed, note=note[:300], proof_hash=proof_hash, checked_by=by[:80])
    db.add(check)
    return check


def apply_review(db: Session, p: MentorProfile, kinds: list[str], by: str, note: str = "") -> None:
    """Record the video-call checks a reviewer ticked. All three at once mean the mentor is fully checked now."""
    for kind in dict.fromkeys(k for k in kinds if k in REVIEW_CHECKS):
        record(db, p.id, kind, True, by, note)
    if "age" in kinds:
        p.adult = True
    if set(REVIEW_CHECKS) <= set(kinds):
        p.checked_at = utcnow()


def latest(db: Session, mentor_ids: list[int]) -> dict[int, dict[str, MentorCheck]]:
    """Each mentor's most recent check of every kind (a later check replaces an earlier one)."""
    out: dict[int, dict[str, MentorCheck]] = {i: {} for i in mentor_ids}
    if not mentor_ids:
        return out
    for c in db.scalars(select(MentorCheck).where(MentorCheck.mentor_id.in_(mentor_ids)).order_by(MentorCheck.created_at, MentorCheck.id)):
        out[c.mentor_id][c.kind] = c
    return out


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def badge(p: MentorProfile, checks: dict[str, MentorCheck], calls_done: int) -> dict[str, Any]:
    """What a student's card shows: each check that passed, when the mentor was last checked, and whether they are new.
    A mentor approved before these checks shows none of them (just "verified", the old way) until they are re-checked."""
    ok = lambda kind: bool(checks.get(kind) and checks[kind].passed)  # noqa: E731
    return {"identity": ok("identity"), "age": ok("age") and p.adult is True, "rank": ok("rank"),
            "college_email": p.college_email_at is not None, "last_checked": _iso(p.checked_at),
            "new": calls_done < settings.MENTOR_NEW_CALLS}


# ---------------------------------------------------------------- the college email code
def _hash(code: str, profile_id: int, email: str) -> str:
    return hmac.new(f"{settings.SECRET_KEY}:college-email".encode(), f"{profile_id}:{email}:{code}".encode(), hashlib.sha256).hexdigest()


def valid_college_email(email: str) -> bool:
    return bool(ACADEMIC.fullmatch(email.strip()))


def wait_before_resend(p: MentorProfile) -> int:
    sent = (p.college_email_pending or {}).get("sent")
    if not sent:
        return 0
    return max(0, int(RESEND_AFTER_S - (utcnow() - datetime.fromisoformat(sent)).total_seconds()))


def start_code(p: MentorProfile, email: str) -> str:
    code = f"{secrets.randbelow(10**6):06d}"
    now = utcnow()
    p.college_email_pending = {"email": email, "code_hash": _hash(code, p.id, email), "tries": 0, "sent": now.isoformat(),
                               "expires": (now + timedelta(minutes=CODE_MINUTES)).isoformat()}
    return code


def confirm_code(p: MentorProfile, code: str) -> str | None:
    """None when the code is right (the email is then confirmed), else why not."""
    pend = p.college_email_pending or {}
    if not pend:
        return "Send a code to your college email first."
    if utcnow() > datetime.fromisoformat(pend["expires"]):
        p.college_email_pending = None
        return "That code has expired. Send a new one."
    if pend.get("tries", 0) >= CODE_TRIES:
        p.college_email_pending = None
        return "Too many wrong codes. Send a new one."
    if not hmac.compare_digest(pend["code_hash"], _hash(code.strip(), p.id, pend["email"])):
        p.college_email_pending = {**pend, "tries": pend.get("tries", 0) + 1}
        return "That code isn't right. Check the latest email from StudyMate in your college inbox."
    p.college_email, p.college_email_at, p.college_email_pending = pend["email"], utcnow(), None
    return None


def send_code(to: str, name: str | None, code: str) -> bool:
    first = mailer.greeting_name(name)
    text = (f"Hi {first},\n\nYour code to confirm this college email on StudyMate is {code}\n\nIt works for {CODE_MINUTES} minutes. "
            f"It shows students you really study where you say you do. If you didn't ask for it, ignore this email.\n\n— StudyMate")
    html = (f"<p>Hi {first},</p><p>Your code to confirm this college email on StudyMate is</p>"
            f"<p style=\"font-size:28px;font-weight:700;letter-spacing:6px\">{code}</p><p>It works for {CODE_MINUTES} minutes. It shows "
            f"students you really study where you say you do. If you didn't ask for it, ignore this email.</p><p>— StudyMate</p>")
    return mailer.send(to, f"Your StudyMate college email code: {code}", text, html)


# ---------------------------------------------------------------- warning flags for the admin
def _digits(phone: str | None) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:]


def flags(db: Session, profiles: list[MentorProfile], checks: dict[int, dict[str, MentorCheck]]) -> dict[int, list[str]]:
    """What the admin should look at for each mentor, in plain words. Nothing here blocks anyone by itself."""
    out: dict[int, list[str]] = {p.id: [] for p in profiles}
    if not profiles:
        return out
    every = db.scalars(select(MentorProfile)).all()
    by_phone: dict[str, set[int]] = {}
    by_email: dict[str, set[int]] = {}
    for q in every:
        if _digits(q.phone):
            by_phone.setdefault(_digits(q.phone), set()).add(q.id)
        if q.college_email:
            by_email.setdefault(q.college_email.lower(), set()).add(q.id)
    hashes: dict[str, set[int]] = {}
    for mid, h in db.execute(select(MentorCheck.mentor_id, MentorCheck.proof_hash).where(MentorCheck.proof_hash.is_not(None))):
        hashes.setdefault(h, set()).add(mid)
    waiting: dict[int, str] = {}  # proof files not reviewed yet: fingerprinted now, so a reused file shows before approval
    for q in every:
        data = storage.read(q.proof_path) if q.proof_path else None
        if data is not None:
            waiting[q.id] = fingerprint(data)
            hashes.setdefault(waiting[q.id], set()).add(q.id)
    now = utcnow()
    week, fortnight = now - timedelta(days=7), now - timedelta(days=14)
    recent: dict[int, list[int]] = {p.id: [0, 0] for p in profiles}
    for mid, start in db.execute(select(MentorCall.mentor_id, MentorCall.starts_at).where(
            MentorCall.mentor_id.in_(list(recent)), MentorCall.status.in_(("booked", "done")), MentorCall.starts_at >= fortnight)):
        recent[mid][0 if start >= week else 1] += 1
    for p in profiles:
        f = out[p.id]
        same_phone = by_phone.get(_digits(p.phone), set()) - {p.id}
        if same_phone:
            f.append(f"Same phone as {len(same_phone)} other mentor account{'s' if len(same_phone) > 1 else ''}")
        if p.college_email and len(by_email.get(p.college_email.lower(), set())) > 1:
            f.append("Same college email as another mentor account")
        own = {c.proof_hash for c in checks.get(p.id, {}).values() if c.proof_hash} | ({waiting[p.id]} if p.id in waiting else set())
        if any(len(hashes.get(h, set())) > 1 for h in own):
            f.append("Sent the same proof file as another mentor account")
        if p.status == "approved":
            if p.adult is not True:
                f.append("Age not checked yet: no payouts until it is")
            if p.checked_at is None:
                f.append("Approved before the video-call checks: check identity, age and rank")
            elif now - p.checked_at > timedelta(days=settings.MENTOR_RECHECK_DAYS):
                f.append(f"Last checked over {settings.MENTOR_RECHECK_DAYS // 30} months ago: check again")
        this_week, last_week = recent[p.id]
        if this_week >= 10 and this_week >= 3 * max(1, last_week):
            f.append(f"Calls jumped: {this_week} this week, {last_week} the week before")
    return out


def calls_on_day(db: Session, mentor_id: int, day_start_utc: datetime) -> list[MentorCall]:
    return list(db.scalars(select(MentorCall).where(MentorCall.mentor_id == mentor_id, MentorCall.starts_at >= day_start_utc,
                                                    MentorCall.starts_at < day_start_utc + timedelta(days=1))))


def calls_done(db: Session, mentor_id: int) -> int:
    return db.scalar(select(func.count(MentorCall.id)).where(MentorCall.mentor_id == mentor_id, MentorCall.status == "done")) or 0
