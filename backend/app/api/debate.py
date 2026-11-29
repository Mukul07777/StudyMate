"""Speak & debate. Open without an account, so anyone can try it at once; rate-limited because the AI costs money.
Nothing is stored: the browser sends the whole short transcript with each request."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.ratelimit import limit
from app.services import debate
from app.services.llm import llm

router = APIRouter(prefix="/debate", tags=["debate"])


class Turn(BaseModel):
    who: Literal["student", "bot"]
    text: str = Field(min_length=1, max_length=6000)
    point_id: str | None = Field(None, max_length=60)


class Debate(BaseModel):
    topic_id: str = Field("", max_length=60)
    question: str = Field("", max_length=300)
    lang: Literal["en-IN", "hi-IN"] = "en-IN"
    turns: list[Turn] = Field(min_length=1, max_length=2 * debate.ROUNDS + 2)


def _parts(body: Debate) -> tuple[dict, list[dict]]:
    topic = debate.topic_for(body.topic_id, body.question)
    if topic is None:
        raise HTTPException(status_code=422, detail="Pick a topic or say your own question.")
    if body.turns[-1].who != "student" or not body.turns[-1].text.strip():
        raise HTTPException(status_code=422, detail="Say something first.")
    return topic, [t.model_dump() for t in body.turns]


@router.get("/config")
def config() -> dict:
    return {"ai": llm.available, "rounds": debate.ROUNDS, "topics": debate.topics()}


@router.post("/turn", dependencies=[Depends(limit("debate", 30))])
def turn(body: Debate) -> dict:
    topic, turns = _parts(body)
    return debate.turn(topic, turns, body.lang)


@router.post("/report", dependencies=[Depends(limit("debate-report", 10))])
def report(body: Debate) -> dict:
    topic, turns = _parts(body)
    return debate.report(topic, turns, body.lang)
