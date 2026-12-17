"""Loads rules.md, the plain-English guide behind every AI step of the book agent.

The file is re-read whenever its modification time changes, so edits take
effect without a restart. Set ECHO_RULES_PATH to use a different file.
"""
import hashlib
import os
import re
import threading
from pathlib import Path
from typing import Dict, Tuple

STEPS = {"guide": "Guide", "find": "Find", "fix": "Fix", "voices": "Voices"}
DEFAULT_PATH = Path(__file__).with_name("rules.md")

_lock = threading.Lock()
# path, mtime_ns, version, sections
_cache: Tuple[str, int, str, Dict[str, str]] = ("", -1, "", {})


def _path() -> Path:
    return Path(os.environ.get("ECHO_RULES_PATH") or DEFAULT_PATH)


def _parse(text: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
    parts = re.split(r"^##[ \t]+(.+?)[ \t]*$", text, flags=re.MULTILINE)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        sections[name.strip().lower()] = body.strip()
    return sections


def _load() -> Tuple[str, Dict[str, str]]:
    global _cache
    path = _path()
    with _lock:
        mtime = path.stat().st_mtime_ns
        if _cache[0] != str(path) or _cache[1] != mtime:
            data = path.read_bytes()
            version = hashlib.sha1(data).hexdigest()[:12]
            _cache = (str(path), mtime, version, _parse(data.decode("utf-8")))
        return _cache[2], _cache[3]


def rules_version() -> str:
    return _load()[0]


def step_rules_version(step: str) -> str:
    """Version of the rules one step reads (General + its own section): editing another step's section leaves it."""
    sections = _load()[1]
    body = f"{sections.get('general', '')}\n\n{sections.get(STEPS[step].lower(), '')}"
    return hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]


def rules_for(step: str) -> str:
    if step not in STEPS:
        raise ValueError(f"Unknown agent step {step!r}; expected one of {', '.join(STEPS)}.")
    sections = _load()[1]
    parts = []
    for title in ("General", STEPS[step]):
        body = sections.get(title.lower())
        if not body:
            raise ValueError(f"rules.md has no '## {title}' section.")
        parts.append(f"## {title}\n{body}")
    return "\n\n".join(parts)
