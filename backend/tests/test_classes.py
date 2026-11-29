"""Classes (a teacher sees a class's progress) and the parent link (a parent sees one child's)."""
from datetime import timedelta

from app.core.database import SessionLocal
from app.models._util import utcnow
from app.models.mock import MockTest
from app.models.study_day import StudyDay
from app.models.weak import WeakTopic
from app.services import syllabus
from app.services.progress import INDIA


def _user(client, email, name, exam="jee"):
    r = client.post("/api/auth/register", json={"accepted_terms": True, "email": email, "full_name": name, "password": "correct-horse-1", "exam_target": exam})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["user"]["id"]


def _studied(uid):
    """Two days of study, a weak chapter and a submitted test."""
    syl = syllabus.get("jee")
    chapter = next(iter(syl.by_id.values()))
    today = (utcnow() + INDIA).date()  # a study day is the student's own (Indian) day, as the heartbeat stores it
    with SessionLocal() as db:
        db.add_all([StudyDay(user_id=uid, day=today, minutes=50, last_beat_at=utcnow()), StudyDay(user_id=uid, day=today - timedelta(days=1), minutes=40, last_beat_at=utcnow()),
                        StudyDay(user_id=uid, day=today - timedelta(days=20), minutes=300, last_beat_at=utcnow()),
                    WeakTopic(user_id=uid, chapter_id=chapter.id, misses=3, status="open"),
                    WeakTopic(user_id=uid, chapter_id=list(syl.by_id)[1], misses=1, status="cleared"),
                    MockTest(user_id=uid, title="JEE Main mock", status="submitted", score=120, max_score=300, submitted_at=utcnow())])
        db.commit()
    return chapter


def test_a_teacher_sees_the_class_and_only_their_own(client):
    teacher, _ = _user(client, "class.teacher@example.com", "Meera Rao")
    asha, asha_id = _user(client, "class.asha@example.com", "Asha Verma")
    ravi, ravi_id = _user(client, "class.ravi@example.com", "Ravi Kumar", exam="college_cse")
    other, _ = _user(client, "class.other@example.com", "Someone Else")
    chapter = _studied(asha_id)
    topics = [t.id for t in chapter.topics][:2]
    for t in topics:
        assert client.put(f"/api/prep/topics/{t}", headers=asha, json={"done": True}).status_code < 300, t

    assert client.post("/api/classes", headers=teacher, json={"name": "x"}).status_code == 422
    room = client.post("/api/classes", headers=teacher, json={"name": "  Batch  A 2027 "}).json()
    assert room["name"] == "Batch A 2027" and len(room["code"]) == 6 and room["students"] == 0
    assert client.post("/api/classes/join", headers=asha, json={"code": "ZZZZZZ"}).status_code == 404
    assert client.post("/api/classes/join", headers=teacher, json={"code": room["code"]}).status_code == 409
    for h in (asha, asha, ravi):  # joining twice changes nothing
        joined = client.post("/api/classes/join", headers=h, json={"code": f" {room['code'].lower()} "})
        assert joined.status_code == 200 and joined.json()["teacher"] == "Meera Rao"
    assert client.get("/api/classes", headers=teacher).json()["teaching"][0]["students"] == 2
    assert [c["name"] for c in client.get("/api/classes", headers=asha).json()["joined"]] == ["Batch A 2027"]

    assert client.get(f"/api/classes/{room['id']}", headers=asha).status_code == 404   # a student can't open the dashboard
    assert client.get(f"/api/classes/{room['id']}", headers=other).status_code == 404
    view = client.get(f"/api/classes/{room['id']}", headers=teacher).json()
    a, r = view["students"]
    assert (a["name"], r["name"]) == ("Asha Verma", "Ravi Kumar") and r["exam"] == "B.Tech CSE"
    assert a["week_minutes"] == 90 and a["days"][-2:] == [40, 50] and a["streak"] == 2 and a["today_minutes"] == 50
    assert a["syllabus"]["done"] == len(topics) and a["syllabus"]["total"] > 100 and a["weak_count"] == 1
    assert a["weak"] == [{"id": chapter.id, "chapter": chapter.name, "subject": chapter.subject}]
    assert a["last_test"]["percent"] == 40 and a["tests_week"] == 1
    assert r["week_minutes"] == 0 and r["last_test"] is None and r["weak"] == [] and r["syllabus"]["total"] > 0
    assert view["weakest"] == [{"id": chapter.id, "chapter": chapter.name, "subject": chapter.subject, "students": 1}]
    assert view["totals"]["students"] == 2 and view["totals"]["active_week"] == 1 and view["totals"]["avg_week_minutes"] == 45

    assert client.post(f"/api/classes/{room['id']}/leave", headers=ravi).status_code == 204
    assert client.delete(f"/api/classes/{room['id']}/students/{asha_id}", headers=other).status_code == 404
    assert client.delete(f"/api/classes/{room['id']}/students/{asha_id}", headers=teacher).status_code == 204
    assert client.get(f"/api/classes/{room['id']}", headers=teacher).json()["students"] == []
    assert client.delete(f"/api/classes/{room['id']}", headers=teacher).status_code == 204
    assert client.get("/api/classes", headers=teacher).json() == {"teaching": [], "joined": []}


def test_the_parent_link_shows_a_week_and_can_be_taken_back(client):
    kid, kid_id = _user(client, "parent.kid@example.com", "Asha Verma")
    _studied(kid_id)
    assert client.get("/api/parent/link", headers=kid).json()["token"] is None
    assert client.post("/api/parent/link").status_code == 401
    token = client.post("/api/parent/link", headers=kid).json()["token"]
    assert client.get("/api/parent/link", headers=kid).json()["token"] == token

    seen = client.get(f"/api/parent/view/{token}")  # no sign-in
    assert seen.status_code == 200
    seen = seen.json()
    assert seen["name"] == "Asha" and seen["week_minutes"] == 90 and seen["last_test"]["title"] == "JEE Main mock" and seen["weak_count"] == 1
    assert "email" not in seen and "user_id" not in seen

    again = client.post("/api/parent/link", headers=kid).json()["token"]  # a new link: the old one stops
    assert again != token and client.get(f"/api/parent/view/{token}").status_code == 404
    assert client.get(f"/api/parent/view/{again}").status_code == 200
    assert client.delete("/api/parent/link", headers=kid).status_code == 204
    assert client.get(f"/api/parent/view/{again}").status_code == 404 and client.get("/api/parent/view/short").status_code == 404


def test_teachers_and_parents_see_slips_and_gaps(client):
    """Checked working reaches the people who act on it: the teacher sees which chapters the class loses marks in,
    careless or conceptual (counts only, nobody named); the parent sees this week's slips, gaps and roots fixed."""
    from app.models.gap import GapTrace
    from app.models.working import WorkingCheck

    teacher, _ = _user(client, "split.teacher@example.com", "Meera Rao")
    a, a_id = _user(client, "split.a@example.com", "Asha Verma")
    b, b_id = _user(client, "split.b@example.com", "Ravi Kumar")
    room = client.post("/api/classes", headers=teacher, json={"name": "Batch S"}).json()
    for h in (a, b):
        client.post("/api/classes/join", headers=h, json={"code": room["code"]})
    ch = next(iter(syllabus.get("jee").by_id.values()))
    info = {"chapter": {"id": ch.id, "name": ch.name, "subject": ch.subject}}
    with SessionLocal() as db:
        db.add_all([WorkingCheck(user_id=a_id, chapter_id=ch.id, question="q1", verdict="wrong", error_type="sign", result=info),
                    WorkingCheck(user_id=b_id, chapter_id=ch.id, question="q2", verdict="wrong", error_type="concept", result=info),
                    WorkingCheck(user_id=b_id, chapter_id=ch.id, question="q3", verdict="wrong", error_type="concept", result=info),
                    WorkingCheck(user_id=a_id, chapter_id=ch.id, question="q4", verdict="right", error_type=None, result=info),
                    WorkingCheck(user_id=a_id, chapter_id=ch.id, question="old", verdict="wrong", error_type="concept", result=info,
                                 created_at=utcnow() - timedelta(days=40)),
                    GapTrace(user_id=b_id, chapter_id=ch.id, title="x", chain=[], status="fixed")])
        db.commit()
    split = client.get(f"/api/classes/{room['id']}", headers=teacher).json()["mistakes"]
    assert (split["checked"], split["students"], split["slips"], split["gaps"]) == (4, 2, 1, 2)
    assert split["chapters"] == [{"chapter_id": ch.id, "chapter": ch.name, "subject": ch.subject, "students": 2,
                                  "slips": 1, "gaps": 2, "top": "Concept gap"}]
    token = client.post("/api/parent/link", headers=b).json()["token"]
    seen = client.get(f"/api/parent/view/{token}").json()
    assert seen["mistakes_week"] == {"checked": 2, "slips": 0, "gaps": 2} and seen["roots_fixed_week"] == 1


def test_the_bridge_report_says_who_needs_support_and_what_moved(client):
    """One page a college can file (NAAC 2.2.1): how learners were found, who needs support and by which rule, what
    was delivered and what moved. Only the class's own teacher can open it."""
    from app.models.gap import GapTrace
    from app.models.working import WorkingCheck

    teacher, _ = _user(client, "report.teacher@example.com", "Meera Rao")
    a, a_id = _user(client, "report.a@example.com", "Asha Verma")
    b, b_id = _user(client, "report.b@example.com", "Ravi Kumar")
    other, _ = _user(client, "report.other@example.com", "Someone Else")
    room = client.post("/api/classes", headers=teacher, json={"name": "First year A"}).json()
    for h in (a, b):
        client.post("/api/classes/join", headers=h, json={"code": room["code"]})
    link = {"chapter_id": "r.trig", "name": "Trigonometry", "subject": "Mathematics", "cls": 10, "idea": "sin and cos", "why": "",
            "check": {"q": "?", "options": ["a", "b"], "answer": 0}}
    with SessionLocal() as db:
        db.add_all([GapTrace(user_id=a_id, chapter_id="x", title="Torque", chain=[link], root=0, status="found"),
                    GapTrace(user_id=b_id, chapter_id="x", title="Torque", chain=[link], root=0, status="fixed",
                             retest={"before": {"items": [1, 2, 3], "right": 1, "choices": None},
                                     "after": {"items": [1, 2, 3], "right": 3, "choices": None}}),
                    WorkingCheck(user_id=b_id, chapter_id="x", question="q", verdict="wrong", error_type="sign", result={})])
        db.commit()
    assert client.get(f"/api/classes/{room['id']}/report", headers=other).status_code == 404
    assert client.get(f"/api/classes/{room['id']}/report", headers=a).status_code == 404
    rep = client.get(f"/api/classes/{room['id']}/report", headers=teacher).json()
    assert rep["class"]["name"] == "First year A" and rep["students_total"] == 2 and len(rep["method"]) == 3
    assert rep["levels"] == {"needs_support": 1, "on_track": 1, "advanced": 0} and "root gap" in rep["criteria"]["needs_support"]
    first = rep["students"][0]
    assert first["name"] == "Asha Verma" and first["level"] == "needs_support" and first["open_roots"] == 1
    assert rep["programme"]["fixed"] == 1 and rep["outcomes"]["before"] == 33 and rep["outcomes"]["after"] == 100
    assert rep["roots"]["roots"][0]["name"] == "Trigonometry" and rep["mistakes"]["slips"] == 1
