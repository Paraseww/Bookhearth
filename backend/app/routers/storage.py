"""The space Echo's saved voices take, and clearing them (a cleared voice is made again when it is listened to)."""
import os
from typing import Iterator

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app import config
from app.auth import current_user

router = APIRouter(dependencies=[Depends(current_user)])


class SavedVoices(BaseModel):
    bytes: int


def _voice_files() -> Iterator[os.DirEntry]:
    """Chapter voices (``units``) and summary voices. Not ``sessions``: the voice playing now, removed at every start."""
    for folder, endings in ((config.UNITS_DIR, (".flac", ".words.json")), (config.AUDIO_DIR, (".mp3", ".mp3.words.json"))):
        try:
            with os.scandir(folder) as entries:
                yield from [e for e in entries if e.name.endswith(endings) and e.is_file(follow_symlinks=False)]
        except FileNotFoundError:
            pass


def _size() -> int:
    total = 0
    for entry in _voice_files():
        try:
            total += entry.stat().st_size
        except OSError:  # gone meanwhile
            pass
    return total


@router.get("/api/storage/voices", response_model=SavedVoices)
def saved_voices():
    return SavedVoices(bytes=_size())


@router.delete("/api/storage/voices", response_model=SavedVoices)
def clear_saved_voices():
    """Answers with what is left: a file in use right now stays."""
    for entry in _voice_files():
        try:
            os.remove(entry.path)
        except OSError:
            pass
    return SavedVoices(bytes=_size())
