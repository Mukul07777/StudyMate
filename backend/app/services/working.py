"""Check my working: the student's rough work under a question, read by a model that sees images and checked step by
step, the way a good teacher marks a copy. It finds the FIRST step that goes wrong, says what kind of slip it is (a
sign or a sum, or a real gap in an idea), and, when the question's chapter has a root-cause chain (services/gaps), which
earlier chapter the slip comes from. That joins three things no other app joins:

    the scribble  ->  the exact wrong step  ->  the root gap years behind it  ->  the five-minute fix (gaps.lesson)

Every check is kept (never the drawing, only what was read), so the student gets a mistake fingerprint (careless or
conceptual?), a slip that lands on a root counts as evidence for silent tracing (gaps.suspects), and the tutor
(``tutor``) answers follow-ups knowing the step, the root gaps and the slips: one personal tutor, opened from a
question or from a chapter."""
from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models._util import utcnow
from app.models.flashcard import Flashcard
from app.models.gap import GapTrace, PrereqMap
from app.models.mock import BankQuestion, MockTest
from app.models.user import User
from app.models.weak import WeakTopic
from app.models.working import WorkingCheck
from app.services import ai, gaps, syllabus, vision, weak
from app.services.llm import LLMUnavailable, fix_latex, llm, restore_backslashes
from app.services.syllabus import Chapter, Syllabus

log = logging.getLogger("studymate.working")

# what went wrong, in a teacher's words; the first four are slips (the idea was there), the rest are gaps in the idea
ERRORS: dict[str, str] = {
    "arithmetic": "Arithmetic slip", "sign": "Sign slip", "units": "Units slip", "misread": "Misread the question",
    "formula": "Wrong formula", "setup": "Wrong set-up", "concept": "Concept gap", "algebra": "Algebra", "incomplete": "Stopped early",
}
CARELESS = frozenset({"arithmetic", "sign", "units", "misread"})
MAX_STEPS = 20
FINGERPRINT_WINDOW = 40  # the latest checks a fingerprint is drawn from
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # the app shrinks photos first; this only lets an unshrunk one through
CONFIDENCE = ("sure", "unsure")
SURE_GAP_WEIGHT = 2  # a gap the student was sure about is a blind spot: it counts double in the weak spots
REVEAL_MAX = 2       # the hint ladder: 0 a nudge, 1 what went wrong, 2 the corrected step


class WorkingError(ValueError):
    """Bad input the student can fix (an empty pad, a question that isn't theirs)."""


PAD_LINE = "solved this question on a rough pad. The image is their own handwriting (a stylus or a\nfinger, so it can be messy)."
PHOTO_LINE = ("solved this question on paper. The image is a phone photo of their working: it may be tilted, shadowed or\n"
              "blurred, and may include printed text, the printed question, working for other questions, or crossed-out lines.\n"
              "Read ONLY the working for THIS question: ignore printed text and crossed-out work. If you cannot find working for\n"
              "this question in the photo, treat the page as unreadable.")

PROMPT = """A {exam} student {source_line} Read their working and check it the way a great teacher marks a copy: find the FIRST step
that goes wrong, not just whether the final answer is right.

Question: \"\"\"{question}\"\"\"
{extra}
Return ONLY a JSON object:
{{"readable": true or false (false when there is no working in the image that can be read),
  "steps": [{{"text": "each step you read, in order, as the student wrote it (math in LaTeX inside $...$)", "ok": true or false}}],
  "first_wrong": the index in steps of the first wrong step, or null when every step is right,
  "verdict": "right" (the working reaches the correct answer) | "wrong" | "incomplete" (right so far, but it stops early),
  "error_type": null when right, else exactly one of: {errors},
  "what_went_wrong": one or two sentences to the student about that exact step (null when right),
  "hint": a question or a nudge that lets them find the fix themselves, without giving the answer away (null when right),
  "fix": the corrected step with its math (null when right),
  "root_link": {root_rule},
  "earlier_idea": the earlier, school-level idea this mistake shows is shaky, in a few words; null for a pure slip}}
Rules: a slip in a sum or a sign is a slip ("arithmetic" / "sign"), not a gap in the concept: say so kindly. Never invent
steps the student did not write. Steps with no mistake are "ok": true."""


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).strip()


def find_chapter(syl: Syllabus | None, chapter_id: str | None, topic: str | None, subject: str | None) -> Chapter | None:
    """The question's chapter: by id when the page knows it, else by the topic's name (practice sets know only that)."""
    if chapter_id and (ch := gaps.chapter(syl, chapter_id)):
        return ch
    want = _norm(topic or "")
    if not syl or len(want) < 3:
        return None
    pool = [c for c in syl.chapters if not subject or _norm(c.subject) == _norm(subject)] or list(syl.chapters)
    for c in pool:
        if _norm(c.name) == want:
            return c
    for c in pool:
        name = _norm(c.name)
        if len(name) >= 5 and (name in want or want in name):
            return c
    words = set(want.split()) - {"and", "of", "the", "in", "a", "to"}
    best, score = None, 0.0
    for c in pool:
        theirs = set(_norm(c.name).split()) - {"and", "of", "the", "in", "a", "to"}
        if words and theirs:
            s = len(words & theirs) / len(words | theirs)
            if s > score:
                best, score = c, s
    return best if score >= 0.5 else None


def _text(value: Any, limit: int = 800) -> str | None:
    s = str(value or "").strip()
    return fix_latex(restore_backslashes(s))[:limit] if s and s.lower() != "null" else None


def _index(value: Any, size: int) -> int | None:
    try:
        i = int(value)
    except (TypeError, ValueError):
        return None
    return i if 0 <= i < size else None


def _prompt(user: User, question: str, options: list[str], answer: int | None, chosen: int | None, chain: list[dict],
            solution: str | None = None, *, source: str = "pad") -> str:
    extra = []
    if options:
        extra.append("Options:\n" + "\n".join(f"{'ABCD'[i] if i < 4 else i + 1}. {o}" for i, o in enumerate(options[:6])))
    if answer is not None and 0 <= answer < len(options):
        extra.append(f"The correct option is {'ABCD'[answer] if answer < 4 else answer + 1}.")
    if chosen is not None and 0 <= chosen < len(options):
        extra.append(f"The student picked {'ABCD'[chosen] if chosen < 4 else chosen + 1}.")
    if solution and solution.strip():
        # with a worked solution to compare against, models find the first wrong step far more reliably
        extra.append('A correct worked solution, for reference only (the student may use a different valid method: judge '
                     'THEIR steps on their own merits, and never copy steps from here into "steps"):\n"""'
                     + solution.replace('"""', "'''").strip()[:2500] + '"""')
    if chain:
        extra.append("This question's chapter rests on these earlier chapters (index: chapter, class: the idea it supplies):\n"
                     + "\n".join(f"{i}: {c['name']}, Class {c.get('cls') or '?'}: {c.get('idea') or c['name']}" for i, c in enumerate(chain)))
        rule = "the index of the earlier chapter above that the mistake really comes from, or null when it is a slip or none fits"
    else:
        rule = "null"
    return PROMPT.format(exam=syllabus.label(user.exam_target), question=question.replace('"""', "'''").strip()[:1500], extra="\n".join(extra) + "\n",
                         source_line=PHOTO_LINE if source == "photo" else PAD_LINE, errors=", ".join(ERRORS), root_rule=rule)


def _read(data: dict[str, Any], chain: list[dict]) -> dict[str, Any]:
    """The model's answer, checked: only fields of the right shape, indexes that point at something."""
    if not data.get("readable", True):
        raise WorkingError("Couldn't read any working on the pad. Write the steps a little larger and try again.")
    steps = []
    raw_steps = data.get("steps") or []
    if not isinstance(raw_steps, list):  # a malformed answer from the model: a clear message, not a 500
        raise WorkingError("Couldn't read the steps clearly. Try again, or write them a little larger.")
    for row in raw_steps[:MAX_STEPS]:
        text = _text(row.get("text") if isinstance(row, dict) else row, 400)
        if text:
            steps.append({"text": text, "ok": bool(row.get("ok", True)) if isinstance(row, dict) else True})
    if not steps:
        raise WorkingError("Couldn't read any working on the pad. Write the steps a little larger and try again.")
    first = _index(data.get("first_wrong"), len(steps))
    if first is None:
        first = next((i for i, s in enumerate(steps) if not s["ok"]), None)
    verdict = data.get("verdict") if data.get("verdict") in ("right", "wrong", "incomplete") else ("wrong" if first is not None else "right")
    if verdict == "right":
        first = None
    error = data.get("error_type") if data.get("error_type") in ERRORS else None
    if verdict != "right" and error is None:
        error = "incomplete" if verdict == "incomplete" else "concept"
    if verdict == "right":
        error = None
    root = _index(data.get("root_link"), len(chain)) if verdict != "right" and error not in CARELESS else None
    return {"steps": steps, "first_wrong": first, "verdict": verdict, "error_type": error,
            "what_went_wrong": _text(data.get("what_went_wrong"), 600) if verdict != "right" else None,
            "hint": _text(data.get("hint"), 400) if verdict != "right" else None,
            "fix": _text(data.get("fix"), 600) if verdict != "right" else None,
            "root": ({k: chain[root].get(k) for k in ("chapter_id", "name", "subject", "cls", "idea")} if root is not None else None),
            "earlier_idea": _text(data.get("earlier_idea"), 160) if verdict != "right" and error not in CARELESS else None}


def _key(text: str) -> str:
    """A question's text reduced to its letters and digits, for "is this the same question" (spacing, markup aside)."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())[:120]


def still_open(db: Session, user: User, question: str) -> bool:
    """Is this a question the student hasn't answered yet: a check in a root-cause trace still being taken, or a
    question of a mock test still running? Checking the working there would hand over the answer."""
    want = _key(question)
    if len(want) < 12:
        return False

    def same(text: str) -> bool:
        k = _key(text)
        return bool(k) and (k.startswith(want[:60]) or want.startswith(k[:60]))

    for t in db.scalars(select(GapTrace).where(GapTrace.user_id == user.id, GapTrace.status == "checking")):
        texts = [(link.get("check") or {}).get("q", "") for link in t.chain or []]
        texts += [item.get("q", "") for item in ((t.retest or {}).get("before") or {}).get("items", [])]
        if any(same(x) for x in texts):
            return True
    running = [i for ids in db.scalars(select(MockTest.question_ids).where(
        MockTest.user_id == user.id, MockTest.status.in_(("ready", "in_progress")))) for i in (ids or [])]
    if running:
        return any(same(q) for q in db.scalars(select(BankQuestion.question).where(BankQuestion.id.in_(running[:400]))))
    return False


def check(db: Session, user: User, syl: Syllabus | None, image: bytes, question: str, options: list[str] | None,
          answer: int | None, chosen: int | None, chapter_id: str | None, topic: str | None, subject: str | None,
          solution: str | None = None, source: str = "pad", confidence: str | None = None) -> WorkingCheck:
    """Read and check one page of working, drawn on the pad or photographed on paper. Raises WorkingError, LLMUnavailable.
    ``confidence``: how sure the student said they were when they answered ("sure" | "unsure"), when the page asked."""
    if not image or len(image) > MAX_IMAGE_BYTES:
        raise WorkingError("The picture of your working is empty or too large.")
    if not question.strip():
        raise WorkingError("Which question is this working for?")
    if still_open(db, user, question):
        raise WorkingError("Answer the question first: then StudyMate checks your working.")
    try:
        jpeg = vision.to_jpeg(image)
    except ValueError as exc:
        raise WorkingError("That isn't an image StudyMate can read.") from exc
    target = find_chapter(syl, chapter_id, topic, subject)
    chain: list[dict] = []
    if target is not None and (kept := db.get(PrereqMap, target.id)) is not None:
        chain = list(kept.chain or [])
    options = [str(o)[:300] for o in (options or [])][:6]
    # a student is waiting: a check takes 2-6 s, so past 8 s the next model is asked too (one Gemini call took 80 s)
    data = vision.read_json([jpeg], _prompt(user, question, options, answer, chosen, chain, solution, source=source), "working_check",
                            max_tokens=2400, timeout=40.0, head_start=8.0)
    read = _read(data, chain)
    row = WorkingCheck(user_id=user.id, chapter_id=target.id if target else None, question=question.strip()[:2000],
                       verdict=read["verdict"], error_type=read["error_type"],
                       root_chapter_id=read["root"]["chapter_id"] if read["root"] else None,
                       result={**read, "options": options, "answer": answer, "chosen": chosen,
                               "chapter": {"id": target.id, "name": target.name, "subject": target.subject} if target else None,
                               "has_chain": bool(chain), "source": source,
                               "confidence": confidence if confidence in CONFIDENCE else None})
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        if added := follow_up(db, user, syl, row, target):
            row.result = {**(row.result or {}), "added": added}
            db.commit()
            db.refresh(row)
    except Exception:  # the check itself is saved: a follow-up that fails must never cost the student their result
        log.exception("check %s: follow-up failed", row.id)
        db.rollback()
        db.refresh(row)
    return row


def _card(row: WorkingCheck) -> tuple[str, str] | None:
    """A flashcard from a checked mistake: the question and the student's own wrong step in front, what was wrong and
    the corrected step behind. None when the check gave nothing to put behind it."""
    r = row.result or {}
    why, fix = r.get("what_went_wrong"), r.get("fix")
    if not (why or fix):
        return None
    steps, first = r.get("steps") or [], r.get("first_wrong")
    question = row.question.strip()
    front = question[:500] + ("…" if len(question) > 500 else "")
    if first is not None and 0 <= first < len(steps):
        front += f"\n\nYou wrote: {steps[first]['text']}\n\nWhat is wrong with this step?"
    else:
        front += "\n\nWhere does the working go wrong?"
    back = "\n\n".join(x for x in (why, f"**Correct step:** {fix}" if fix else None,
                                   f"**The idea underneath:** {r['root']['idea']}" if r.get("root") else None) if x)
    return front, back


def follow_up(db: Session, user: User, syl: Syllabus | None, row: WorkingCheck, target: Chapter | None) -> dict[str, Any]:
    """A mistake found in the student's working must not vanish once the card is closed. A gap in an idea joins the open
    weak spots (counted double when the student was sure: a blind spot), so it leads the plan and last-day revision
    until a re-check clears it; every mistake with a fix becomes a flashcard, so spaced review brings it back. No AI."""
    if row.verdict == "right":
        return {}
    r = row.result or {}
    added: dict[str, Any] = {}
    gap = row.error_type not in CARELESS and row.error_type != "incomplete"
    if gap and target is not None and syl is not None and target.id in syl.by_id:
        sure = r.get("confidence") == "sure"
        label = ERRORS.get(row.error_type or "", "A gap")
        weak.add_from_working(db, user.id, target.id, f"Check my working: {label.lower()}" + (", and you were sure (a blind spot)" if sure else ""),
                              SURE_GAP_WEIGHT if sure else 1)
        added["weak_spot"] = {"chapter_id": target.id, "chapter": target.name}
    if card := _card(row):
        front, back = card
        exists = db.scalar(select(Flashcard.id).where(Flashcard.user_id == user.id, Flashcard.front == front).limit(1))
        if exists is None:
            db.add(Flashcard(user_id=user.id, front=front, back=back, topic=(target.name if target else "Check my working")[:200],
                             subject=target.subject if target else None, due_at=utcnow()))
        added["flashcard"] = True
    return added


TYPED_LINE = ("wrote working for this question. StudyMate read their handwriting, and the student has corrected that reading:\n"
              "the steps below are exactly what they wrote. Judge these steps as given; do not change them.")
MAX_STEP_CHARS = 400


def recheck(db: Session, user: User, syl: Syllabus | None, row: WorkingCheck, steps: list[str]) -> WorkingCheck:
    """Check again from the steps as the student corrected them, when StudyMate misread the handwriting (reading the image
    is where checks most often go wrong): text only, no image. The same check is updated, so a misread never counts in
    the fingerprint. Raises WorkingError, LLMUnavailable."""
    steps = [s.strip()[:MAX_STEP_CHARS] for s in steps if s and s.strip()][:MAX_STEPS]
    if not steps:
        raise WorkingError("Write at least one step.")
    r = dict(row.result or {})
    chain: list[dict] = []
    if row.chapter_id and (kept := db.get(PrereqMap, row.chapter_id)) is not None:
        chain = list(kept.chain or [])
    prompt = _prompt(user, row.question, r.get("options") or [], r.get("answer"), r.get("chosen"), chain).replace(PAD_LINE, TYPED_LINE)
    prompt += "\n\nThe student's steps, in order:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps))
    data = llm.json([{"role": "system", "content": prompt}, {"role": "user", "content": "Check these steps."}],
                    max_tokens=2000, temperature=0.0, feature="working_check")
    data["readable"] = True
    if not data.get("steps"):
        data["steps"] = [{"text": s, "ok": True} for s in steps]
    read = _read(data, chain)
    # the steps are the student's, never the model's version of them
    read["steps"] = [{"text": s, "ok": read["steps"][i]["ok"] if i < len(read["steps"]) else True} for i, s in enumerate(steps)]
    if read["first_wrong"] is not None and read["first_wrong"] >= len(steps):
        read["first_wrong"] = None
    had = r.get("added") or {}
    row.verdict, row.error_type = read["verdict"], read["error_type"]
    row.root_chapter_id = read["root"]["chapter_id"] if read["root"] else None
    # the student's "was this right?" was about the old reading: it doesn't carry over to the re-check
    row.result = {**{k: v for k, v in r.items() if k != "feedback"}, **read, "corrected": True, "revealed": 0}
    db.commit()
    db.refresh(row)
    if not had:  # what a first reading already added stays; a corrected reading adds only when nothing was
        try:
            target = gaps.chapter(syl, row.chapter_id) if row.chapter_id else None
            if added := follow_up(db, user, syl, row, target):
                row.result = {**(row.result or {}), "added": added}
                db.commit()
                db.refresh(row)
        except Exception:
            log.exception("recheck %s: follow-up failed", row.id)
            db.rollback()
            db.refresh(row)
    return row


def feedback(db: Session, row: WorkingCheck, agree: bool, note: str | None = None) -> WorkingCheck:
    """The student says whether the check was right. Two things come of it: a live accuracy figure from real use
    (``agreement``), and a growing set of real handwritten checks with a human's verdict on them, which is what a
    better checker is measured and tuned on. The latest answer counts."""
    row.result = {**(row.result or {}), "feedback": {"agree": bool(agree), "note": (note or "").strip()[:300] or None,
                                                       "at": utcnow().isoformat() + "Z"}}
    db.commit()
    db.refresh(row)
    return row


def agreement(db: Session, user_ids: set[int] | None = None) -> dict[str, Any]:
    """How often students agree with their checks: overall, for wrong verdicts (did it find the real mistake?) and for
    "right" ones (no false alarm on correct work), from what they said, never estimated."""
    q = select(WorkingCheck.verdict, WorkingCheck.result)
    if user_ids is not None:
        q = q.where(WorkingCheck.user_id.in_(user_ids or [-1]))
    rated = [(v, (r or {})["feedback"]["agree"]) for v, r in db.execute(q) if isinstance((r or {}).get("feedback"), dict)]

    def rate(rows: list[tuple[str, bool]]) -> int | None:
        return round(100 * sum(a for _, a in rows) / len(rows)) if rows else None

    wrong = [x for x in rated if x[0] != "right"]
    right = [x for x in rated if x[0] == "right"]
    return {"rated": len(rated), "agree_rate": rate(rated), "wrong_rated": len(wrong), "wrong_agree": rate(wrong),
            "right_rated": len(right), "right_agree": rate(right)}


def reveal(db: Session, row: WorkingCheck, level: int) -> WorkingCheck:
    """The student climbed the hint ladder (1: what went wrong, 2: the corrected step). Kept as the highest rung reached:
    how much help a fix needed says something a verdict can't."""
    level = max(0, min(REVEAL_MAX, int(level)))
    if level > int((row.result or {}).get("revealed") or 0):
        row.result = {**(row.result or {}), "revealed": level}
        db.commit()
        db.refresh(row)
    return row


def owned(db: Session, user: User, check_id: int) -> WorkingCheck:
    row = db.get(WorkingCheck, check_id)
    if row is None or row.user_id != user.id:
        raise WorkingError("That check isn't yours.")
    return row


def fingerprint(db: Session, user_id: int) -> dict[str, Any]:
    """How this student loses marks: careless slips or gaps in ideas, from their latest checked working. No AI."""
    rows = db.execute(select(WorkingCheck.verdict, WorkingCheck.error_type).where(WorkingCheck.user_id == user_id)
                      .order_by(WorkingCheck.id.desc()).limit(FINGERPRINT_WINDOW)).all()
    wrong = [e for v, e in rows if v != "right" and e]
    kinds = Counter(wrong)
    slips = sum(n for k, n in kinds.items() if k in CARELESS)
    return {"checked": len(rows), "right": sum(1 for v, _ in rows if v == "right"), "mistakes": len(wrong),
            "slips": slips, "gaps": len(wrong) - slips,
            "careless_share": round(100 * slips / len(wrong)) if wrong else None,
            "kinds": [{"type": k, "label": ERRORS[k], "count": n, "careless": k in CARELESS} for k, n in kinds.most_common()]}


def _again(db: Session, user_id: int, root_chapter_id: str | None) -> dict[str, Any] | None:
    """The same root behind earlier slips too, and the student's own trace of it, when there is one."""
    if not root_chapter_id:
        return None
    times = db.scalar(select(func.count()).select_from(WorkingCheck)
                      .where(WorkingCheck.user_id == user_id, WorkingCheck.root_chapter_id == root_chapter_id)) or 0
    trace = None
    for t in db.scalars(select(GapTrace).where(GapTrace.user_id == user_id, GapTrace.root.is_not(None))
                        .order_by(GapTrace.id.desc()).limit(30)):
        if t.chain and t.root < len(t.chain) and t.chain[t.root]["chapter_id"] == root_chapter_id:
            trace = {"id": t.id, "status": t.status}
            break
    return {"times": times, "trace": trace}


def view(db: Session, row: WorkingCheck) -> dict[str, Any]:
    r = dict(row.result or {})
    return {"id": row.id, "question": row.question, "verdict": row.verdict, "steps": r.get("steps") or [],
            "first_wrong": r.get("first_wrong"), "error_type": row.error_type, "error_label": ERRORS.get(row.error_type or ""),
            "careless": row.error_type in CARELESS, "what_went_wrong": r.get("what_went_wrong"), "hint": r.get("hint"),
            "fix": r.get("fix"), "root": r.get("root"), "earlier_idea": r.get("earlier_idea"), "chapter": r.get("chapter"),
            "has_chain": bool(r.get("has_chain")), "again": _again(db, row.user_id, row.root_chapter_id),
            "fingerprint": fingerprint(db, row.user_id), "created_at": row.created_at.isoformat() if row.created_at else None,
            "confidence": r.get("confidence"), "added": r.get("added") or {}, "revealed": int(r.get("revealed") or 0),
            "corrected": bool(r.get("corrected")),
            "feedback": (r.get("feedback") or {}).get("agree") if isinstance(r.get("feedback"), dict) else None,
            "crowd": crowd(db, row.chapter_id, row.user_id) if row.verdict != "right" else None}


CROWD_MIN_STUDENTS = 3   # an insight from fewer students than this would say more about them than about the chapter
CROWD_MIN_MISTAKES = 5
CROWD_ROWS = 2000        # the latest checks of a chapter, which is plenty to rank its mistakes


def crowd(db: Session, chapter_id: str | None, user_id: int | None = None) -> dict[str, Any] | None:
    """How students across StudyMate go wrong in this chapter, from every checked solution: the commonest kinds of mistake,
    and the earlier ideas most often behind them. Each check makes it sharper for the next student (the more students
    check, the better StudyMate knows where a chapter breaks), which no app that only marks answers can collect. Counts
    only, never a name; nothing until enough students have checked for the picture to be about the chapter."""
    if not chapter_id:
        return None
    rows = db.execute(select(WorkingCheck.user_id, WorkingCheck.error_type, WorkingCheck.root_chapter_id, WorkingCheck.result)
                      .where(WorkingCheck.chapter_id == chapter_id, WorkingCheck.verdict != "right")
                      .order_by(WorkingCheck.id.desc()).limit(CROWD_ROWS)).all()
    mistakes = [(u, e, r, res) for u, e, r, res in rows if e and e != "incomplete"]
    students = {u for u, *_ in mistakes}
    if len(students) < CROWD_MIN_STUDENTS or len(mistakes) < CROWD_MIN_MISTAKES:
        return None
    kinds = Counter(e for _, e, _, _ in mistakes)
    roots: dict[str, dict[str, Any]] = {}
    for u, _, r, res in mistakes:
        if r and (root := (res or {}).get("root")):
            row = roots.setdefault(r, {"name": root.get("name"), "cls": root.get("cls"), "idea": root.get("idea"), "who": set()})
            row["who"].add(u)
    top_root = max(roots.values(), key=lambda x: len(x["who"]), default=None)
    slips = sum(n for k, n in kinds.items() if k in CARELESS)
    return {
        "students": len(students), "mistakes": len(mistakes), "careless_share": round(100 * slips / len(mistakes)),
        "kinds": [{"type": k, "label": ERRORS[k], "share": round(100 * n / len(mistakes))} for k, n in kinds.most_common(3)],
        "root": ({"name": top_root["name"], "cls": top_root["cls"], "idea": top_root["idea"], "students": len(top_root["who"])}
                 if top_root and len(top_root["who"]) >= 2 else None),
        "you_too": bool(user_id and user_id in students and len(students) > 1),
    }


CLASS_WINDOW_DAYS = 30
CLASS_SHOWN = 6


def class_split(db: Session, user_ids: list[int], days: int = CLASS_WINDOW_DAYS) -> dict[str, Any]:
    """Where a class loses marks in its own checked working, chapter by chapter, split into careless slips and gaps in
    an idea: "slow down" and "re-teach" are different lessons. Counts only: no student is named (as gaps.batch_roots)."""
    out: dict[str, Any] = {"checked": 0, "students": 0, "slips": 0, "gaps": 0, "chapters": []}
    if not user_ids:
        return out
    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(WorkingCheck.user_id, WorkingCheck.chapter_id, WorkingCheck.verdict, WorkingCheck.error_type,
                             WorkingCheck.result).where(WorkingCheck.user_id.in_(user_ids), WorkingCheck.created_at >= since)).all()
    chapters: dict[str, dict[str, Any]] = {}
    for uid, chapter_id, verdict, error, result in rows:
        if verdict == "right" or not error or error == "incomplete":
            continue
        slip = error in CARELESS
        out["slips" if slip else "gaps"] += 1
        if not chapter_id:
            continue
        info = (result or {}).get("chapter") or {}
        c = chapters.setdefault(chapter_id, {"chapter_id": chapter_id, "chapter": info.get("name") or chapter_id,
                                             "subject": info.get("subject"), "who": set(), "slips": 0, "gaps": 0, "kinds": Counter()})
        c["who"].add(uid)
        c["slips" if slip else "gaps"] += 1
        c["kinds"][error] += 1
    out["checked"] = len(rows)
    out["students"] = len({r[0] for r in rows})
    ranked = sorted(chapters.values(), key=lambda c: (-len(c["who"]), -(c["slips"] + c["gaps"]), c["chapter"]))
    out["chapters"] = [{"chapter_id": c["chapter_id"], "chapter": c["chapter"], "subject": c["subject"], "students": len(c["who"]),
                        "slips": c["slips"], "gaps": c["gaps"], "top": ERRORS[c["kinds"].most_common(1)[0][0]]}
                       for c in ranked[:CLASS_SHOWN]]
    return out


def root_evidence(db: Session, user_id: int) -> list[tuple[str, str]]:
    """(the question's chapter, the earlier chapter the slip came from) for every checked slip that landed on a root:
    silent tracing counts these next to mock-test misses (gaps.suspects)."""
    return [(c, r) for c, r in db.execute(select(WorkingCheck.chapter_id, WorkingCheck.root_chapter_id)
                                          .where(WorkingCheck.user_id == user_id, WorkingCheck.root_chapter_id.is_not(None),
                                                 WorkingCheck.chapter_id.is_not(None))).all()]


# ---------------------------------------------------------------- the tutor

TUTOR_SYSTEM = """You are StudyMate, a personal tutor for one {exam} student. Unlike a general chatbot you know this student:
what they are working on, the exact step they got wrong, the earlier gaps behind their trouble, and how they usually lose
marks (below). Use it: connect your answer to their step and their gaps whenever it helps, and say so plainly ("this is
the same Class 10 idea that tripped you in torque").
Teach like a patient teacher: one idea at a time, short lines, a worked line of math when it helps, and end with ONE
short question back that makes them think (not when they only asked for the answer). Markdown and LaTeX ($...$).
Under 170 words unless the question truly needs more. If they ask something unrelated to studies, gently steer back."""


def _student(db: Session, user: User, syl: Syllabus | None) -> str:
    lines = []
    if roots := gaps.open_roots(db, user.id):
        lines.append("Root gaps found and not fixed yet: " + "; ".join(
            f"{r['root']} (Class {r['cls'] or '?'} {r['chapter']}, behind {r['stuck_on']})" for r in roots[:4]))
    fixed = db.scalars(select(GapTrace).where(GapTrace.user_id == user.id, GapTrace.status == "fixed").limit(4)).all()
    if fixed:
        lines.append("Gaps they fixed: " + "; ".join(t.chain[t.root]["idea"] for t in fixed if t.root is not None and t.chain))
    weak = db.scalars(select(WeakTopic).where(WeakTopic.user_id == user.id, WeakTopic.status == "open")
                      .order_by(WeakTopic.misses.desc()).limit(5)).all()
    if weak:
        lines.append("Weak chapters: " + ", ".join(gaps.chapter(syl, w.chapter_id).name if gaps.chapter(syl, w.chapter_id) else w.chapter_id
                                                   for w in weak))
    fp = fingerprint(db, user.id)
    if fp["mistakes"]:
        lines.append(f"How they lose marks (last {fp['checked']} checked solutions): "
                     + ", ".join(f"{k['label'].lower()} x{k['count']}" for k in fp["kinds"][:4])
                     + (f"; {fp['careless_share']}% are careless slips" if fp["careless_share"] is not None else ""))
    return "\n".join(f"- {line}" for line in lines) or "- Nothing yet: this is one of their first questions."


def _on_this(row: WorkingCheck) -> str:
    r = row.result or {}
    steps = "\n".join(f"{i + 1}. {s['text']}{'  <- first wrong step' if i == r.get('first_wrong') else ''}"
                      for i, s in enumerate(r.get("steps") or []))
    root = r.get("root")
    return (f"The question: {row.question}\nTheir working, as read from their working:\n{steps}\n"
            f"Verdict: {row.verdict}" + (f"; {ERRORS.get(row.error_type or '', '')}: {r.get('what_went_wrong')}" if row.verdict != "right" else "")
            + (f"\nCorrect step: {r.get('fix')}" if r.get("fix") else "")
            + (f"\nThe earlier chapter it comes from: {root['name']} (Class {root.get('cls') or '?'}): {root.get('idea')}" if root else ""))


def tutor(db: Session, user: User, syl: Syllabus | None, question: str, history: list[dict[str, str]],
          row: WorkingCheck | None = None, chapter: Chapter | None = None) -> dict[str, Any]:
    """One tutor, opened from a checked question (``row``) or from a chapter (``chapter``), knowing the student.
    Raises LLMUnavailable."""
    system = TUTOR_SYSTEM.format(exam=syllabus.label(user.exam_target))
    system += f"\n\nAbout this student:\n{_student(db, user, syl)}"
    if row is not None:
        system += f"\n\nWhat they are working on right now:\n{_on_this(row)}"
    elif chapter is not None:
        kept = db.get(PrereqMap, chapter.id)
        rests = "; ".join(f"{c['name']} (Class {c.get('cls') or '?'}): {c.get('idea')}" for c in (kept.chain if kept else None) or [])
        system += f"\n\nThe chapter they opened the tutor from: {chapter.name} ({chapter.subject})." + (f"\nIt rests on: {rests}" if rests else "")
    if rule := ai.language_rule(user.language):
        system += f"\n\nLanguage: {rule}"
    messages = [{"role": "system", "content": system}]
    for turn in history[-8:]:
        if turn.get("role") in ("user", "assistant") and turn.get("content"):
            messages.append({"role": turn["role"], "content": str(turn["content"])[:1500]})
    messages.append({"role": "user", "content": question.strip()[:1500] + ai.REPLY_IN.get(user.language or "", "")})
    return {"answer": fix_latex(llm.chat(messages, max_tokens=700, temperature=0.4, feature="tutor"))}


__all__ = ["CARELESS", "ERRORS", "LLMUnavailable", "WorkingError", "check", "find_chapter", "fingerprint", "follow_up", "owned",
           "recheck", "reveal", "root_evidence", "tutor", "view"]
