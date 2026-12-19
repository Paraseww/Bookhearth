"""One cast per book (character voices, 2026-12-17): the characters Claude named, and each one's fixed voice.

Stored in the book's library entry as ``entry["cast"] = {"characters": {name: {"gender", "voice", "lines",
"chapters"}}}``. Pure functions; voices are chosen by code, never by Claude:

- a character keeps its voice for the whole book;
- only characters with a line get a voice (Claude may list characters who are only mentioned); a voice held by
  someone with no lines left (a chapter cast again) is freed, never heard, so nothing changes for the listener;
- the characters who speak most choose first; a new character takes the voice Claude chose for it (from the free
  voices' descriptions, by its age and manner) when that voice is free and of its gender, else the next free one;
- when a gender's voices are all taken, a new character shares the voice of the least-heard character who does
  not speak in this chapter (if every holder speaks in it, the least-heard one's voice is shared anyway);
- voices sharing a part sound alike (Fenrir and the Fenrir + Echo blend): a character never gets a voice sharing a
  part with the voice of another character speaking in the same chapter, unless no free voice is left without one;
- a character with no known gender takes the next free voice of either gender (else the least-heard one's);
- a gender Claude learns in a later chapter (it was "unknown") is kept for the rest of the book; a voice
  given before it was known that belongs to the other gender is swapped for one of the right gender;
- before a chapter is cast, the characters its guide names (made in the guide's own call) give their genders:
  a known character's "unknown" is filled, other names are kept as ``cast["hints"]`` and used when that
  character first speaks and Claude cannot tell; Claude's own "male"/"female" for a new character comes first;
- another name Claude says is a known character's (``same_as``: "Darcy" for "Mr. Darcy") is kept in
  ``cast["aliases"]`` and always means that character, in later chapters too.
"""
import re
from typing import Any, Dict, List, Optional, Sequence, Set

from app.services.dialogue.quotes import Quote

NARRATOR = "narrator"
GENDERS = ("female", "male")


def new_cast() -> Dict[str, Any]:
    return {"characters": {}, "aliases": {}}


def _key(name: str) -> str:
    return " ".join(name.lower().split())


def voice_parts(voice: str) -> Set[str]:
    """The real voices a voice is made of: itself, or a blend's two (``blend_am_fenrir_am_echo``)."""
    return set(re.findall(r"a[fm]_[a-z]+", voice)) or ({voice} if voice else set())


def quote_number(value: Any) -> Optional[int]:
    """A quote number from Claude's answer: 12, "12" or "Q12"; None when it is none."""
    text = str(value if value is not None else "").strip().lstrip("Qq")
    return int(text) if text.isdigit() else None


def find_character(cast: Dict[str, Any], name: str) -> Optional[str]:
    """The cast's own spelling of ``name`` (names match whatever their capitals)."""
    want = _key(name)
    known = next((known for known in cast["characters"] if _key(known) == want), None)
    if known is None:
        known = cast.get("aliases", {}).get(want)
    return known if known in cast["characters"] else None


def aliases_of(cast: Dict[str, Any], name: str) -> List[str]:
    """The other names a character goes by, as Claude first wrote them."""
    return [alias for alias, known in cast.get("alias_names", {}).items() if known == name]


def _add_alias(cast: Dict[str, Any], alias: str, known: str) -> None:
    if find_character(cast, alias) is None:
        cast.setdefault("aliases", {})[_key(alias)] = known
        cast.setdefault("alias_names", {})[alias] = known


def _add(cast: Dict[str, Any], name: str, gender: str) -> str:
    known = find_character(cast, name)
    if gender not in GENDERS:
        gender = cast.get("hints", {}).get(_key(name), "unknown")
    if known is None:
        cast["characters"][name] = {"gender": gender, "voice": "", "lines": 0, "chapters": []}
        return name
    entry = cast["characters"][known]
    if entry["gender"] not in GENDERS and gender in GENDERS:
        entry["gender"] = gender  # once known it stays; a known gender is never flipped
    return known


def clean_characters(value: Any) -> List[Dict[str, str]]:
    """``[{"name", "gender"}]`` from a reply (gender "male", "female" or "unknown"); anything else is dropped."""
    out: List[Dict[str, str]] = []
    for c in value if isinstance(value, list) else []:
        if isinstance(c, dict) and str(c.get("name") or "").strip():
            gender = str(c.get("gender") or "").strip().lower()
            item = {"name": str(c["name"]).strip(), "gender": gender if gender in GENDERS else "unknown"}
            description = " ".join(str(c.get("description") or "").split())[:120]
            if description:
                item["description"] = description  # age and manner: Claude chooses a voice that suits it
            out.append(item)
    return out


def apply_genders(cast: Dict[str, Any], characters: Sequence[Dict[str, str]]) -> None:
    """The chapter's characters from its guide: fills genders before any voice is given. A known gender is never
    changed; names not in the cast yet only become hints (no one gets a voice for not speaking)."""
    for c in characters:
        gender = c.get("gender")
        if gender not in GENDERS or _key(c.get("name") or "") in ("", NARRATOR):
            continue
        known = find_character(cast, c["name"])
        if known is not None:
            if cast["characters"][known]["gender"] not in GENDERS:
                cast["characters"][known]["gender"] = gender
        else:
            cast.setdefault("hints", {}).setdefault(_key(c["name"]), gender)


def forget_chapter(cast: Dict[str, Any], chapter_id: str) -> None:
    """Takes a chapter's lines out of the counts before it is cast again (its text changed), so none count twice.
    Voices stay."""
    for entry in cast["characters"].values():
        entry["lines"] -= entry.get("by_chapter", {}).pop(chapter_id, 0)


def apply_answer(cast: Dict[str, Any], answer: Dict[str, Any], quotes: Sequence[Quote],
                 chapter_id: str) -> Dict[int, str]:
    """Adds Claude's answer for a chapter to the cast; returns who speaks each quote (``"narrator"`` when not said)."""
    for c in answer.get("characters") or []:
        if isinstance(c, dict) and str(c.get("name") or "").strip() and _key(str(c["name"])) != NARRATOR:
            name = str(c["name"]).strip()
            same = find_character(cast, str(c.get("same_as") or "").strip()) if c.get("same_as") else None
            if same is not None:
                _add_alias(cast, name, same)
            else:
                known = _add(cast, name, str(c.get("gender") or "").lower())
                wish = str(c.get("voice") or "").strip()
                if wish and not cast["characters"][known]["voice"]:
                    cast["characters"][known]["wish"] = wish  # checked when voices are given
    said: Dict[int, str] = {}
    for item in answer.get("quotes") or []:
        if not isinstance(item, dict):
            continue
        q = quote_number(item.get("q"))
        if q is not None:
            said[q] = str(item.get("speaker") or "").strip()
    who: Dict[int, str] = {}
    for quote in quotes:
        name = said.get(quote.q, "")
        if not name or _key(name) == NARRATOR:
            who[quote.q] = NARRATOR
            continue
        known = find_character(cast, name) or _add(cast, name, "unknown")
        entry = cast["characters"][known]
        entry["lines"] += 1
        by_chapter = entry.setdefault("by_chapter", {})
        by_chapter[chapter_id] = by_chapter.get(chapter_id, 0) + 1
        if chapter_id not in entry["chapters"]:
            entry["chapters"].append(chapter_id)
        who[quote.q] = known
    return who


def described_age(text: str) -> Optional[float]:
    """The age a description gives: "about 45" -> 45, "about 10 to 12" -> 11, "about 50-60" -> 55, "mid 50s" -> 55;
    None without a number."""
    found = re.search(r"\b(\d{1,3})\s*(?:-|to)\s*(\d{1,3})\b", text or "")
    if found:
        return (int(found.group(1)) + int(found.group(2))) / 2
    found = re.search(r"\bmid\s+(\d)0s\b", text or "")
    if found:
        return int(found.group(1)) * 10 + 5
    found = re.search(r"\b(\d{1,3})\b", text or "")
    return float(found.group(1)) if found else None


def _closest_in_age(free: List[str], age: Optional[float], notes: Optional[Dict[str, str]]) -> str:
    """The free voice whose described age is nearest ``age`` (voices with no age last); else the first free one."""
    if age is None or not notes:
        return free[0]

    def distance(v: str) -> float:
        own = described_age(notes.get(v, ""))
        return abs(own - age) if own is not None else 1000.0

    return min(free, key=distance)


def _refusal(cast: Dict[str, Any], name: str, wish: str, pool: List[str], gender: str) -> str:
    """Why Claude's voice choice for ``name`` cannot be used, in words Claude is told when asked again."""
    if not wish:
        return "No voice was chosen for them."
    owner = next((n for n, c in cast["characters"].items() if c["voice"] == wish and n != name), None)
    if owner:
        return f"{wish} already belongs to {owner}; every character needs a voice of their own."
    if wish not in pool:
        kind = f"a free {gender} voice" if gender in GENDERS else "one of the free voices"
        return f"{wish} is not {kind}."
    return f"{wish} cannot be used."


def assign_voices(cast: Dict[str, Any], speaking: Set[str], female: List[str], male: List[str],
                  notes: Optional[Dict[str, str]] = None, ages: Optional[Dict[str, float]] = None,
                  hold: bool = False) -> Dict[str, str]:
    """Gives every voiceless character with a line a voice (``speaking``: the names heard in this chapter).

    Claude chooses (user, 2026-12-19): its choice is used whenever it keeps the two guards, the character's gender
    and one voice per character. With ``hold``, a character whose choice breaks one (not one with no choice) stays
    voiceless and comes back
    in ``{name: why}``, so Claude can be asked again; otherwise it gets the free voice nearest its age (``ages``,
    from the guide, against the voices' descriptions in ``notes``)."""
    chars = cast["characters"]
    held: Dict[str, str] = {}
    for c in chars.values():
        if c["lines"] <= 0:
            c["voice"] = ""  # never heard: their voice goes back to the pool
    pools = {"female": list(female), "male": list(male)}
    for c in chars.values():
        # Voiced while the gender was unknown, and the voice is the other gender's: choose again below.
        if c["voice"] and c["gender"] in GENDERS and pools[c["gender"]] and c["voice"] not in pools[c["gender"]]:
            c["voice"] = ""
    waiting = sorted((n for n, c in chars.items() if not c["voice"] and c["gender"] in GENDERS and c["lines"] > 0),
                     key=lambda n: -chars[n]["lines"])
    # Then the speakers whose gender is not known: a voice of either gender, so they are not read by the narrator.
    waiting += sorted((n for n, c in chars.items() if not c["voice"] and c["gender"] not in GENDERS and c["lines"]),
                      key=lambda n: -chars[n]["lines"])
    pools["unknown"] = pools["female"] + pools["male"]
    for name in waiting:
        gender = chars[name]["gender"]
        pool = pools[gender if gender in GENDERS else "unknown"]
        if not pool:
            continue
        taken = {c["voice"] for c in chars.values() if c["voice"]}
        free = [v for v in pool if v not in taken]
        wish = chars[name].pop("wish", "")
        if wish in free:
            chars[name]["voice"] = wish  # Claude's choice: of the character's gender and nobody else's
            continue
        if wish:
            chars[name]["refused_wish"] = wish  # kept so a surprising voice can be explained later
        if hold and free and wish:  # no choice at all: no question worth a call, the nearest age below
            held[name] = _refusal(cast, name, wish, pool, gender)
            continue
        if free:
            chars[name]["voice"] = _closest_in_age(free, (ages or {}).get(name), notes)
            continue

        chars[name]["voice"] = min(pool, key=lambda v, me=name: (_in_chapter(chars, v, speaking, me), _heard(chars, v)))
    return held


def _heard(chars: Dict[str, Any], voice: str) -> int:
    return sum(c["lines"] for c in chars.values() if c["voice"] == voice)


def _in_chapter(chars: Dict[str, Any], voice: str, speaking: Set[str], me: str) -> bool:
    return any(c["voice"] == voice and n in speaking for n, c in chars.items() if n != me)


def voice_of(cast: Dict[str, Any], speaker: str, narrator: str) -> str:
    """The voice that reads ``speaker``'s words: their own, else the narrator's."""
    if not speaker or _key(speaker) == NARRATOR:
        return narrator
    known = find_character(cast, speaker)
    return (cast["characters"][known]["voice"] if known else "") or narrator
