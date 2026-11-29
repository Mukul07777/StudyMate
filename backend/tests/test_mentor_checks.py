"""Checking mentors properly (the fake-mentor lesson): an 18+ declaration, approval only after the video-call checks,
a record of every check kept after the proof is deleted, a college-email code, warning flags for the admin, payouts
only to mentors checked 18+ and only after the hold, and a limit on calls a day for a new mentor."""
import re

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.mentor import MentorProfile
from app.services import mailer
from app.services import mentor_checks as checks
from tests.test_calls import _mentorship
from tests.test_mentors import _admin, _apply, _user

ALL = ["identity", "age", "rank"]


def _pending_row(client, admin, name, status="pending"):
    return next(p for p in client.get(f"/api/admin/mentors?status={status}", headers=admin).json() if p["name"] == name)


def _card(client, student, name):
    return next(m for m in client.get("/api/mentors", headers=student).json()["mentors"] if m["name"] == name)


def test_approval_needs_the_video_call_checks_and_keeps_a_record(client, monkeypatch):
    mentor = _user(client, "checked.mentor@example.com", name="Ishaan Verma", role="mentor")
    student = _user(client, "checked.student@example.com")
    admin = _admin(client, monkeypatch)

    # mentors must say they are 18 or older (and StudyMate checks it on the call)
    no = _apply(client, mentor, over_18="false")
    assert no.status_code == 422 and "18" in no.json()["detail"]
    assert _apply(client, mentor).status_code == 201

    row = _pending_row(client, admin, "Ishaan Verma")
    assert row["checks"] == {"identity": False, "age": False, "rank": False, "college_email": False, "last_checked": None, "new": True}
    # one photo of a rank card is no longer enough: approving needs all three checks from the video call
    for ticked in ([], ["identity", "rank"]):
        r = client.post(f"/api/admin/mentors/{row['id']}/review", headers=admin, json={"approve": True, "checks": ticked})
        assert r.status_code == 422 and "video call" in r.json()["detail"]
    assert client.post(f"/api/admin/mentors/{row['id']}/review", headers=admin, json={"approve": True, "checks": ALL}).json()["status"] == "approved"

    # the proof file is gone, but what was checked, by whom and the file's fingerprint stay
    done = _pending_row(client, admin, "Ishaan Verma", "approved")
    kinds = {h["kind"]: h for h in done["history"]}
    assert set(kinds) == {"document", "identity", "age", "rank"} and all(h["passed"] and h["by"] == "admin@studymate" for h in kinds.values())
    assert not done["has_proof"]
    with SessionLocal() as db:
        from app.models.mentor import MentorCheck
        doc = db.query(MentorCheck).filter(MentorCheck.mentor_id == row["id"], MentorCheck.kind == "document").one()
        assert re.fullmatch(r"[0-9a-f]{64}", doc.proof_hash) and doc.proof_hash == checks.fingerprint(b"\x89PNG fake")

    # the student's card says exactly what was checked, and that the mentor is new
    card = _card(client, student, "Ishaan Verma")
    assert card["verified"] and card["checks"]["identity"] and card["checks"]["age"] and card["checks"]["rank"]
    assert card["checks"]["last_checked"] and card["checks"]["new"] and not card["checks"]["college_email"]


def test_the_fake_mentor_case_flags_and_payouts(client, monkeypatch):
    """A mentor approved the old way (no checks), sending the same proof file as someone else, gets flagged, and can't
    be paid until a person has checked they are 18 or older."""
    admin = _admin(client, monkeypatch)
    first = _user(client, "real.iitian@example.com", name="Real Iitian", role="mentor")
    copy = _user(client, "patna.copy@example.com", name="Copied Proof", role="mentor")
    assert _apply(client, first).status_code == 201 and _apply(client, copy).status_code == 201  # the same proof bytes
    flagged = _pending_row(client, admin, "Copied Proof")
    assert "Sent the same proof file as another mentor account" in flagged["flags"]
    assert any(f.startswith("Same phone as") for f in flagged["flags"])

    # approved before the checks existed: no age on record
    client.post(f"/api/admin/mentors/{flagged['id']}/review", headers=admin, json={"approve": True, "checks": ALL})
    with SessionLocal() as db:
        p = db.get(MentorProfile, flagged["id"])
        p.adult, p.checked_at = None, None
        db.commit()
    old = _pending_row(client, admin, "Copied Proof", "approved")
    assert "Age not checked yet: no payouts until it is" in old["flags"]
    assert "Approved before the video-call checks: check identity, age and rank" in old["flags"]
    r = client.post(f"/api/admin/mentors/{flagged['id']}/payouts", headers=admin, json={"amount_inr": 1, "note": "x"})
    assert r.status_code == 409 and "18 or older" in r.json()["detail"]

    # a re-check on a call clears the flags; with nothing earned there is still nothing to pay
    assert client.post(f"/api/admin/mentors/{flagged['id']}/checks", headers=admin, json={"checks": []}).status_code == 422
    assert client.post(f"/api/admin/mentors/{flagged['id']}/checks", headers=admin, json={"checks": ["nonsense"]}).status_code == 422
    rechecked = client.post(f"/api/admin/mentors/{flagged['id']}/checks", headers=admin, json={"checks": ALL, "note": "Re-checked on video"}).json()
    assert rechecked["checks"]["age"] and rechecked["checks"]["last_checked"]
    old = _pending_row(client, admin, "Copied Proof", "approved")
    assert not any("Age not checked" in f or "Approved before" in f for f in old["flags"])
    r = client.post(f"/api/admin/mentors/{flagged['id']}/payouts", headers=admin, json={"amount_inr": 1, "note": "x"})
    assert r.status_code == 409 and "Only ₹0" in r.json()["detail"]


def test_college_email_code(client, monkeypatch):
    mentor = _user(client, "college.mail@example.com", name="Nisha Rao", role="mentor")
    other = _user(client, "college.mail2@example.com", name="Other Mentor", role="mentor")
    _apply(client, mentor)
    _apply(client, other)
    sent = []
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "studymate@test")
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html=None: sent.append((to, text)) or True)

    assert client.post("/api/mentors/me/college-email", headers=mentor, json={"email": "nisha@gmail.com"}).status_code == 422
    assert client.post("/api/mentors/me/college-email/confirm", headers=mentor, json={"code": "123456"}).status_code == 422  # nothing sent
    r = client.post("/api/mentors/me/college-email", headers=mentor, json={"email": "Nisha.Rao@IITB.ac.in"})
    assert r.status_code == 200 and r.json()["sent_to"] == "nisha.rao@iitb.ac.in"
    assert client.post("/api/mentors/me/college-email", headers=mentor, json={"email": "nisha.rao@iitb.ac.in"}).status_code == 429  # wait
    to, text = sent[-1]
    code = re.search(r"\b(\d{6})\b", text).group(1)
    assert to == "nisha.rao@iitb.ac.in"
    assert client.get("/api/mentors/me", headers=mentor).json()["profile"]["college_email_sent_to"] == "nisha.rao@iitb.ac.in"
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/api/mentors/me/college-email/confirm", headers=mentor, json={"code": wrong}).status_code == 422
    me = client.post("/api/mentors/me/college-email/confirm", headers=mentor, json={"code": code}).json()
    assert me["college_email"] == "nisha.rao@iitb.ac.in" and me["checks"]["college_email"]
    # one college inbox proves one mentor
    r = client.post("/api/mentors/me/college-email", headers=other, json={"email": "nisha.rao@iitb.ac.in"})
    assert r.status_code == 409
    assert checks.valid_college_email("a@nitt.edu") and checks.valid_college_email("b@student.aiims.edu.in")
    assert not checks.valid_college_email("c@yahoo.co.in")


def test_a_new_mentor_takes_a_few_calls_a_day(client, monkeypatch):
    mentor, student, admin, mid = _mentorship(client, monkeypatch, "newcap", price=0)
    monkeypatch.setattr(settings, "MENTOR_NEW_DAILY_CALLS", 1)
    slots = client.get(f"/api/mentors/mentorships/{mid}/calls", headers=student).json()["slots"]
    first = slots[0]["starts_at"]
    same_day = next(s["starts_at"] for s in slots[1:] if s["starts_at"][:10] == first[:10])
    other_day = next(s["starts_at"] for s in slots if s["starts_at"][:10] != first[:10])
    assert client.post(f"/api/mentors/mentorships/{mid}/calls", headers=student, json={"starts_at": first, "agenda": ""}).status_code == 201
    r = client.post(f"/api/mentors/mentorships/{mid}/calls", headers=student, json={"starts_at": same_day, "agenda": ""})
    assert r.status_code == 409 and "new on StudyMate" in r.json()["detail"]
    assert client.post(f"/api/mentors/mentorships/{mid}/calls", headers=student, json={"starts_at": other_day, "agenda": ""}).status_code == 201
    # once they have a record, the limit is gone
    monkeypatch.setattr(settings, "MENTOR_NEW_CALLS", 0)
    assert client.post(f"/api/mentors/mentorships/{mid}/calls", headers=student, json={"starts_at": same_day, "agenda": ""}).status_code == 201
