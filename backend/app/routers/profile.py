"""The reader's profile: name, avatar, books finished, time listened, and their achievements."""
import datetime
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import deps
from app.accounts import AVATARS, User
from app.auth import current_user, owns_path_book
from app.services import achievements

router = APIRouter()
_User = Depends(current_user)


class Profile(BaseModel):
    saved: bool  # the reader chose their name and avatar (the name may be empty)
    name: str
    avatar: str
    books_finished: int
    books_this_year: int
    listened_seconds: float
    daily_seconds: float  # listened per day, over the last 7 days
    new_achievements: List[str]  # earned, not shown to the reader yet
    rewards: List[str]  # the avatars won so far
    favourites: List[str]  # book ids, the newest first


class ProfileChange(BaseModel):
    name: Optional[str] = Field(None, max_length=500)
    avatar: Optional[Literal[AVATARS + tuple(achievements.REWARDS)]] = None


class ShelfChapter(BaseModel):
    id: str
    title: str
    chapter_number: Optional[int]
    kind: str
    word_count: int


class Favourite(BaseModel):
    on: bool


class Listened(BaseModel):
    seconds: float = Field(gt=0, le=3600)


class Achievement(BaseModel):
    id: str
    at: Optional[float]  # when it was earned (seconds), None: not yet
    now: float
    goal: int


class Achievements(BaseModel):
    achievements: List[Achievement]


class Seen(BaseModel):
    ids: List[str] = Field(max_length=100)


def _profile(user: User) -> dict:
    states = achievements.state(deps.accounts, user.id)
    return {**deps.accounts.get_profile(user.id), "rewards": achievements.rewards(states), "books_this_year": deps.accounts.finished_this_year(user.id),
            "favourites": deps.accounts.get_favourites(user.id), "daily_seconds": deps.accounts.daily_average(user.id),
            "new_achievements": [a["id"] for a in states if a["at"] is not None and not a["seen"]]}


@router.get("/api/profile", response_model=Profile)
def get_profile(user: User = _User):
    return _profile(user)


@router.put("/api/profile", response_model=Profile)
def save_profile(change: ProfileChange, user: User = _User):
    if change.avatar in achievements.REWARDS and change.avatar not in _profile(user)["rewards"]:
        raise HTTPException(status_code=422, detail="This avatar is not won yet.")
    deps.accounts.set_profile(user.id, change.name, change.avatar)
    return _profile(user)


@router.post("/api/profile/listened", response_model=Profile)
def add_listened(more: Listened, user: User = _User):
    """The voice played for this long since the last time (Echo sends it every quarter of a minute)."""
    deps.accounts.add_listened(user.id, more.seconds)
    achievements.listened_at(deps.accounts, user.id, datetime.datetime.now().hour)
    return _profile(user)


@router.get("/api/profile/chapters", response_model=Dict[str, List[ShelfChapter]])
def shelf_chapters(user: User = _User):
    """Per book: the profile shows the time left in one and the notes of all of them."""
    return deps.store.shelf_chapters(user.id)


@router.put("/api/profile/favourites/{book_id}", response_model=Profile, dependencies=[Depends(owns_path_book)])
def set_favourite(book_id: str, favourite: Favourite, user: User = _User):
    deps.accounts.set_favourite(user.id, book_id, favourite.on)
    return _profile(user)


@router.get("/api/profile/achievements", response_model=Achievements)
def get_achievements(user: User = _User):
    return {"achievements": achievements.state(deps.accounts, user.id)}


@router.post("/api/profile/achievements/seen", response_model=Profile)
def see_achievements(seen: Seen, user: User = _User):
    deps.accounts.see_achievements(user.id, seen.ids)
    return _profile(user)
