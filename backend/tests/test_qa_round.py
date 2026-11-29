"""Regressions from the hard-test round (Nov 2026): each test pins a bug that real use or a crafted request could hit."""
from datetime import date, datetime, timedelta

from sqlalchemy import select, text

from app.api import quiz
from app.core import ratelimit
from app.core.config import settings
from app.core.database import SessionLocal
from app.models.campus import CampusPost
from app.models.study_day import StudyDay
from app.models.user import User
from app.services import account, progress


def _register(client, email, **extra):
    body = {"accepted_terms": True, "email": email, "full_name": "QA Student", "password": "correct-horse-1", "exam_target": "jee", **extra}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["user"]["id"]


def test_an_account_with_ask_a_senior_posts_can_be_deleted_with_foreign_keys_enforced(client):
    # Postgres always enforces foreign keys (SQLite only when asked): the erase used to fail on the posts
    _, uid = _register(client, "qa.erase@example.com")
    _, other = _register(client, "qa.erase.other@example.com")
    with SessionLocal() as db:
        db.execute(text("PRAGMA foreign_keys=ON"))
        try:
            q = CampusPost(user_id=uid, college="iiitd", subject="Linear Algebra", kind="question", body="How do I find a basis?")
            db.add(q)
            db.flush()
            db.add(CampusPost(user_id=other, college="iiitd", subject="Linear Algebra", kind="answer", parent_id=q.id, body="Row-reduce."))
            theirs = CampusPost(user_id=other, college="iiitd", subject="Linear Algebra", kind="question", body="Rank?")
            db.add(theirs)
            db.flush()
            db.add(CampusPost(user_id=uid, college="iiitd", subject="Linear Algebra", kind="answer", parent_id=theirs.id, body="Count pivots."))
            db.commit()
            account.delete_everything(db, db.get(User, uid))
            assert db.get(User, uid) is None
            left = db.scalars(select(CampusPost.body).where(CampusPost.user_id.in_([uid, other]))).all()
            assert left == ["Rank?"]  # their question and its answers went, their answer elsewhere too
        finally:
            db.rollback()
            db.execute(text("PRAGMA foreign_keys=OFF"))


def test_answers_a_screen_reports_are_rate_limited_capped_and_clamped(client, monkeypatch):
    h, uid = _register(client, "qa.attempts@example.com")
    monkeypatch.setattr(quiz, "ATTEMPTS_PER_DAY", 3)
    body = {"question": "2+2?", "q_type": "mcq", "correct": True, "score": 99999}
    ids = [client.post("/api/quiz/attempt", headers=h, json=body).json()["id"] for _ in range(5)]
    assert ids[:3] == [i for i in ids[:3] if i] and ids[3:] == [None, None]  # past the day's cap: not stored
    board = client.get("/api/leaderboard?scope=everyone&period=all", headers=h).json()
    assert board["me"]["answered"] == 3
    from app.models.quiz_attempt import QuizAttempt
    with SessionLocal() as db:
        assert {a.score for a in db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == uid))} == {10.0}


def test_typing_a_classmates_email_wrong_from_one_address_does_not_lock_them_out(client, monkeypatch):
    _register(client, "qa.victim@example.com")
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    ratelimit.reset()
    bad = {"email": "qa.victim@example.com", "password": "wrong-password-1"}
    for _ in range(8):
        assert client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "10.1.1.1"}).status_code == 401
    assert client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "10.1.1.1"}).status_code == 429
    good = {"email": "qa.victim@example.com", "password": "correct-horse-1"}
    assert client.post("/api/auth/login", json=good, headers={"X-Forwarded-For": "10.2.2.2"}).status_code == 200


def test_a_teacher_sees_tonights_late_study_on_the_right_day(client, monkeypatch):
    # 00:30 in India is 19:00 UTC the day before: the student's study day is already the new one
    _, uid = _register(client, "qa.latenight@example.com")
    monkeypatch.setattr(progress, "utcnow", lambda: datetime(2026, 11, 22, 19, 0))
    with SessionLocal() as db:
        db.add(StudyDay(user_id=uid, day=date(2026, 11, 23), minutes=40))
        db.commit()
        s = progress.summaries(db, [db.get(User, uid)])[uid]
    assert s["today_minutes"] == 40 and s["streak"] == 1


def test_a_nul_character_never_reaches_the_database(client):
    h, uid = _register(client, "qa.nul@example.com", full_name="Asha\u0000 Verma")
    with SessionLocal() as db:
        assert db.get(User, uid).full_name == "Asha Verma"


def test_a_number_too_big_for_the_database_is_a_clean_422(client):
    h, _ = _register(client, "qa.huge@example.com")
    r = client.get(f"/api/notes/{2 ** 70}", headers=h)
    assert r.status_code in (404, 422), r.text
