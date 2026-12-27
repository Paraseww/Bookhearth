"""The reader's profile: their name, their avatar, how many books they finished and how long they listened."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import deps
from app.accounts import AVATARS, User
from app.auth import current_user

router = APIRouter()
_User = Depends(current_user)


class Profile(BaseModel):
    saved: bool  # the reader chose their name and avatar (the name may be empty)
    name: str
    avatar: str
    books_finished: int
    listened_seconds: float


class ProfileChange(BaseModel):
    name: Optional[str] = Field(None, max_length=500)
    avatar: Optional[Literal[AVATARS]] = None


class Listened(BaseModel):
    seconds: float = Field(gt=0, le=3600)


@router.get("/api/profile", response_model=Profile)
def get_profile(user: User = _User):
    return deps.accounts.get_profile(user.id)


@router.put("/api/profile", response_model=Profile)
def save_profile(change: ProfileChange, user: User = _User):
    return deps.accounts.set_profile(user.id, change.name, change.avatar)


@router.post("/api/profile/listened", response_model=Profile)
def add_listened(more: Listened, user: User = _User):
    """The voice played for this long since the last time (Echo sends it every half minute)."""
    return deps.accounts.add_listened(user.id, more.seconds)
