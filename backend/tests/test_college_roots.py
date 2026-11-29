"""Root cause for B.Tech: a college chapter traces back through earlier semesters into school Classes 8-12.

A first-year student stuck on Differential Calculus is usually missing Class 11 limits or Class 12 continuity, and a
second-year one stuck on network analysis is missing Basic Electrical Engineering or Class 12 current electricity.
JEE, NEET, GATE and school students must see exactly what they saw before.
"""
import pytest

from app.services import gaps, syllabus


def _q(answer=1):
    return {"q": "Which is right?", "options": ["a", "b", "c", "d"], "answer": answer, "explain": "because"}


def _chapter(syl, name=None, subject=None, index=0):
    if name:
        return next(c for c in syl.chapters if c.name == name)
    return [c for c in syl.chapters if c.subject == subject][index]


def test_a_first_year_chapter_reaches_class_11_and_12():
    syl = syllabus.get("college_ee")
    target = _chapter(syl, name="Differential Calculus")
    pool = gaps.candidates(syl, target)
    school = [c for c in pool if c.id not in syl.by_id]
    assert {c.cls for c in school} == {8, 9, 10, 11, 12}  # Class 11-12 used to be left out for college
    assert any(c.cls == 11 and c.subject == "Mathematics" for c in pool)
    assert {c.subject for c in pool} == {"Mathematics"}  # no languages, no other course for the first chapter


def test_a_second_year_chapter_rests_on_first_year_courses_and_school():
    syl = syllabus.get("college_ee")
    target = _chapter(syl, subject="Network Analysis and Synthesis")
    pool = gaps.candidates(syl, target)
    own = [c for c in pool if c.id in syl.by_id]
    assert any(c.subject == "Basic Electrical Engineering" for c in own)
    assert any(c.cls == 12 and c.subject == "Physics" for c in pool if c.id not in syl.by_id)
    assert all(1 <= c.cls < target.cls for c in own if c.subject != target.subject)  # nothing from later semesters
    assert not any(c.subject == "Communication Skills" for c in own)  # unrelated courses stay out


def test_every_first_and_second_year_course_maps_to_school_subjects():
    for branch in syllabus.COLLEGE_BRANCHES:
        for c in syllabus.get(branch).chapters:
            if 1 <= c.cls <= 4:
                assert gaps.family(c.subject, college=True) != (c.subject, "Mathematics"), c.subject


@pytest.mark.parametrize("course, first", [
    ("Engineering Mathematics I", "Mathematics"), ("Engineering Physics", "Physics"), ("Data Structures", "Computer Science"),
    ("Engineering Chemistry", "Chemistry"), ("Cell Biology", "Biology"), ("Electrical Machines I", "Physics"),
    ("Machine Learning", "Computer Science"), ("Computer Networks", "Computer Science"), ("Network Analysis and Synthesis", "Physics"),
])
def test_course_names_find_their_school_subject(course, first):
    assert gaps.family(course, college=True)[0] == first


def test_the_college_chain_goes_down_semesters_then_classes(client, auth, monkeypatch):
    syl = syllabus.get("college_ee")
    target = _chapter(syl, subject="Network Analysis and Synthesis")
    pool = gaps.candidates(syl, target)
    basic = next(c for c in pool if c.subject == "Basic Electrical Engineering")
    phys12 = next(c for c in pool if c.cls == 12 and c.subject == "Physics" and c.id not in syl.by_id)
    sci10 = next(c for c in pool if c.cls == 10 and c.subject == "Science" and c.id not in syl.by_id)
    maths11 = next(c for c in pool if c.cls == 11 and c.subject == "Mathematics" and c.id not in syl.by_id)
    sent = {}

    def fake_json(messages, **kw):
        sent["messages"] = messages
        return {"chain": [
            {"chapter_id": basic.id, "idea": "Kirchhoff's laws", "why": "used directly", "check": _q(1)},
            {"chapter_id": phys12.id, "idea": "Ohm's law", "why": "under KVL", "check": _q(2)},
            {"chapter_id": sci10.id, "idea": "current and voltage", "why": "under Ohm's law", "check": _q(0)},
            {"chapter_id": maths11.id, "idea": "goes back up a class", "why": "x", "check": _q(3)},  # dropped: up from Class 10
        ]}

    monkeypatch.setattr(gaps.llm, "json", fake_json)
    monkeypatch.setattr(syllabus, "of", lambda user, whole=False: syl)

    r = client.post("/api/gaps", headers=auth, json={"chapter_id": target.id})
    assert r.status_code == 200, r.text
    chain = r.json()["chain"]
    assert [link["chapter_id"] for link in chain] == [basic.id, phys12.id, sci10.id]
    # a course is "Your course" (no class, and never its semester shown as a class); school links keep their class
    assert [link["cls"] for link in chain] == [None, 12, 10]

    system, user = sent["messages"][0]["content"], sent["messages"][1]["content"]
    assert system == gaps.TRACE_SYSTEM_COLLEGE.format(most=gaps.MAX_LINKS)
    assert "Class 12 or earlier" in system and "earlier semesters first" in system
    assert f"{basic.id} | Semester {basic.cls} | Basic Electrical Engineering" in user
    assert f"{phys12.id} | Class 12 | Physics" in user
    assert "| Class 1 |" not in user and "| Class 2 |" not in user  # a semester is never written as a class


def test_jee_tracing_is_unchanged(monkeypatch):
    syl = syllabus.get("jee")
    target = next(c for c in syl.chapters if c.id == "physics.rotational-motion")
    sent = {}

    def fake_json(messages, **kw):
        sent["messages"] = messages
        return {"chain": []}

    monkeypatch.setattr(gaps.llm, "json", fake_json)
    with pytest.raises(gaps.GapError):
        gaps._ask_chain(syl, target, None)
    assert sent["messages"][0]["content"] == gaps.TRACE_SYSTEM.format(most=gaps.MAX_LINKS)
    assert "Class 10 or earlier" in sent["messages"][0]["content"]
    assert "CANDIDATES (id | class | subject | chapter):" in sent["messages"][1]["content"]


def test_the_picker_shows_a_college_chapter_by_semester_not_class(client, auth, monkeypatch):
    syl = syllabus.get("college_cse")
    monkeypatch.setattr(syllabus, "of", lambda user, whole=False: syl)
    chapters = client.get("/api/gaps", headers=auth).json()["chapters"]
    ds = next(c for c in chapters if c["subject"] == "Data Structures")
    assert ds["cls"] == 0 and ds["sem"] == _chapter(syl, subject="Data Structures").cls
    assert all(c["cls"] == 0 for c in chapters)
