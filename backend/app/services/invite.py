"""Invite links: a student's own link (<your-site>/signup?ref=<code>) and how many friends joined through it.

The code is the inviter's id, scrambled so it isn't a plain counter of accounts. Nothing is promised to anyone for
inviting (no free access or credit): the link only says who brought whom, so growth can be traced to the students
who drive it.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User

_MUL, _ADD = 7919, 104729


def code_for(user_id: int) -> str:
    n, digits, out = user_id * _MUL + _ADD, "0123456789abcdefghijklmnopqrstuvwxyz", ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out


def user_for(code: str | None) -> int | None:
    """The inviter's id from a code, or None for anything that isn't one."""
    try:
        n = int((code or "").strip().lower()[:12], 36) - _ADD
    except ValueError:
        return None
    return n // _MUL if n > 0 and n % _MUL == 0 else None


def credit(db: Session, user: User, code: str | None) -> None:
    """Note who invited a new account (never themselves, never an account that doesn't exist). The caller commits."""
    inviter = user_for(code)
    if inviter and inviter != user.id and db.get(User, inviter) is not None:
        user.referred_by = inviter


def mine(db: Session, user: User) -> dict:
    joined = db.scalar(select(func.count(User.id)).where(User.referred_by == user.id)) or 0
    return {"code": code_for(user.id), "joined": int(joined)}
