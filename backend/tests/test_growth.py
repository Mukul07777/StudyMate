"""What turns use into growth and proof: invite links that say who brought whom, and students saying whether a check
was right (a live accuracy figure, and real checks with a human verdict on them)."""
import io
import json

from PIL import Image

from app.core.database import SessionLocal
from app.models.user import User
from app.services import invite, vision, working


def _register(client, email, ref=None):
    body = {"accepted_terms": True, "email": email, "full_name": "Ravi K", "password": "correct-horse-1", "exam_target": "jee"}
    if ref is not None:
        body["ref"] = ref
    r = client.post("/api/auth/register", json=body)
    assert r.status_code < 300, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["user"]["id"]


def test_invite_codes_round_trip_and_reject_noise():
    for uid in (1, 7, 123, 98765):
        assert invite.user_for(invite.code_for(uid)) == uid
    for bad in (None, "", "zzzz", "!!", "1", invite.code_for(5) + "x"):
        assert invite.user_for(bad) is None


def test_an_invite_link_credits_the_inviter_once_and_never_themselves(client):
    h, uid = _register(client, "grow.inviter@example.com")
    mine = client.get("/api/auth/invite", headers=h).json()
    assert mine["joined"] == 0 and invite.user_for(mine["code"]) == uid
    _register(client, "grow.friend1@example.com", ref=mine["code"])
    _register(client, "grow.friend2@example.com", ref=mine["code"].upper())
    _register(client, "grow.nobody@example.com", ref="notacode")
    _register(client, "grow.ghost@example.com", ref=invite.code_for(10_000_000))  # no such account
    assert client.get("/api/auth/invite", headers=h).json()["joined"] == 2
    with SessionLocal() as db:
        assert db.query(User).filter(User.email == "grow.nobody@example.com").one().referred_by is None
        assert db.query(User).filter(User.email == "grow.ghost@example.com").one().referred_by is None


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(out, format="PNG")
    return out.getvalue()


def test_students_say_whether_a_check_was_right(client, monkeypatch):
    h, uid = _register(client, "grow.rate@example.com")
    monkeypatch.setattr(vision, "available", lambda: True)
    wrong = {"readable": True, "verdict": "wrong", "first_wrong": 0, "error_type": "sign", "steps": [{"text": "x = -2", "ok": False}],
             "what_went_wrong": "sign", "hint": "check the sign", "fix": "x = 2"}
    right = {"readable": True, "verdict": "right", "steps": [{"text": "x = 2", "ok": True}]}
    ids = []
    for data in (wrong, wrong, right):
        monkeypatch.setattr(vision, "read_json", lambda *a, d=data, **k: d)
        r = client.post("/api/working/check", headers=h, files={"image": ("r.png", _png(), "image/png")},
                        data={"question": "Solve x - 2 = 0 for x, showing each step.", "options": json.dumps([])})
        ids.append(r.json()["id"])
    assert client.get(f"/api/working/{ids[0]}", headers=h).json()["feedback"] is None
    assert client.post(f"/api/working/{ids[0]}/feedback", headers=h, json={"agree": True}).json() == {"feedback": True}
    assert client.post(f"/api/working/{ids[1]}/feedback", headers=h, json={"agree": False, "note": "step 1 was fine"}).status_code == 200
    assert client.post(f"/api/working/{ids[2]}/feedback", headers=h, json={"agree": True}).status_code == 200
    assert client.get(f"/api/working/{ids[1]}", headers=h).json()["feedback"] is False
    with SessionLocal() as db:
        got = working.agreement(db, {uid})
    assert got == {"rated": 3, "agree_rate": 67, "wrong_rated": 2, "wrong_agree": 50, "right_rated": 1, "right_agree": 100}
    other, _ = _register(client, "grow.other@example.com")
    assert client.post(f"/api/working/{ids[0]}/feedback", headers=other, json={"agree": False}).status_code == 404


def test_traction_counts_retention_weekly_actives_and_growth_on_real_students_only():
    from datetime import timedelta

    from app.models._util import utcnow
    from app.models.classroom import ClassMember, Classroom
    from app.models.study_day import StudyDay
    from app.models.working import WorkingCheck
    from app.services import traction

    now = utcnow()
    with SessionLocal() as db:
        before = traction.summary(db)

        def student(name, days_ago, **kw):
            u = User(email=f"{name}@traction.studymate-test.in", full_name=name, hashed_pw="x", exam_target="jee",
                     created_at=now - timedelta(days=days_ago), **kw)
            db.add(u)
            db.flush()
            return u

        back = student("tr.back", 20)          # came back in week 1
        gone = student("tr.gone", 20)          # never came back
        loyal = student("tr.loyal", 40)        # came back in week 4, and studied today
        student("tr.demo", 20, plan="pro").email = "demo.studymate.tr@example.com"  # not a real student: never counted
        friend = student("tr.friend", 2, referred_by=back.id)
        db.add_all([
            StudyDay(user_id=back.id, day=(now - timedelta(days=11)).date(), minutes=25),
            StudyDay(user_id=gone.id, day=(now - timedelta(days=11)).date(), minutes=0),  # opened, didn't study: not active
            StudyDay(user_id=loyal.id, day=(now - timedelta(days=10)).date(), minutes=30),
            StudyDay(user_id=loyal.id, day=now.date(), minutes=15),
            WorkingCheck(user_id=friend.id, question="q", verdict="right", result={"feedback": {"agree": True}}, created_at=now),
        ])
        room = Classroom(code="TRAC01", owner_id=gone.id, name="Batch A")
        db.add(room)
        db.flush()
        db.add_all([ClassMember(class_id=room.id, user_id=u.id) for u in (back, gone, loyal, friend)])
        db.commit()

        after = traction.summary(db)
        delta = lambda f: f(after) - f(before)  # noqa: E731
        assert delta(lambda s: s["students"]) == 4 and delta(lambda s: s["paying"]) == 0
        assert delta(lambda s: s["retention"]["week1"]["cohort"]) == 3       # back, gone, loyal (friend is too new)
        assert delta(lambda s: s["retention"]["week1"]["returned"]) == 1     # back (day 9 after signing up)
        assert delta(lambda s: s["retention"]["week4"]["cohort"]) == 1       # loyal only
        assert delta(lambda s: s["retention"]["week4"]["returned"]) == 1     # loyal (day 30)
        assert delta(lambda s: s["weeks"][-1]["active"]) == 2                # loyal studied, friend checked working
        assert delta(lambda s: s["weeks"][-1]["new"]) == 1 and delta(lambda s: s["weeks"][-1]["checks"]) == 1
        assert delta(lambda s: s["weeks"][-2]["active"]) == 2                # back and loyal, 10-11 days ago
        g0, g1 = before["growth"], after["growth"]
        assert g1["invited"] - g0["invited"] == 1 and g1["invited_30d"] - g0["invited_30d"] == 1
        assert g1["class_joins"] - g0["class_joins"] == 4 and g1["classes"] - g0["classes"] == 1
        assert g1["big_classes"] == g0["big_classes"]                       # 4 is not yet a batch
        assert after["checks"]["rated"] - before["checks"]["rated"] == 1
        assert len(after["weeks"]) == traction.WEEKS
