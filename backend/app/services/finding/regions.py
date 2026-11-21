"""Region spots: one ``layout`` spot for a jumbled area, so fixing sends one picture piece for it.

- ``group(spots)``: three or more layout spots (from any detector) close together
  (each within ``CLUSTER_GAP`` characters of the next, the whole region at most ``REGION_MAX``
  characters; a longer chain is cut into several regions) become one region spot that replaces them.
  The members are kept on the region as ``parts`` (start, end, reason) for the fixing step.
  Layout spots that overlap a region spot are absorbed into it, and overlapping regions merge, but only
  while the result stays within ``REGION_MAX``; a region that can't merge is trimmed to start where the
  one before ends, so picture pieces never overlap. Word spots are kept as they are.
- ``find(text, context)`` (the ``regions`` detector): a speaker-label script (``NAME: ...`` lines, at
  least ``SCRIPT_MIN_LABELS`` labels and two names close together) that shows a sign of being read in the
  wrong order: an ALL-CAPS label in the middle of a line, for a name that also starts a line in the area (two columns read across), two labels with no speech
  between them (labels parted from their lines), or one name ``SAME_NAME_RUN`` times in a row while
  another name speaks too (columns read one after the other). A well-ordered script is left alone.
"""
import re
from typing import Any, Dict, List, Tuple

from app.services.finding.spots import LAYOUT, Spot, spot

NAME = "regions"

CLUSTER_MIN = 3  # layout spots in a cluster...
CLUSTER_GAP = 400  # ...each at most this many characters (about one paragraph) after the previous one
REGION_MAX = 1500  # characters: about half a page, so a region stays one small picture piece
SCRIPT_MIN_LABELS = 3  # speaker labels in a script area...
SCRIPT_GAP = 300  # ...each at most this many characters after the previous label's line
SAME_NAME_RUN = 3  # one speaker this many times in a row reads like a column read on its own

_NAME = r"[A-Z][A-Za-z'.-]*(?: [A-Z][A-Za-z'.-]*){0,2}"
_LINE_LABEL = re.compile(rf"^(?:#{{1,6}}\s+|[-*+]\s+)?(?:\*\*)?({_NAME})(?:\*\*)?:(?:\*\*)?(?=\s|$)")
# Words that label a paragraph rather than a speaker ("Note: ...", "Answer: ...").
NOT_SPEAKERS = frozenset(
    """note notes tip tips example examples answer answers question questions warning hint step summary
    solution exercise source remember caution important definition""".split()
)
_CAPS_LABEL = re.compile(r"(?<=\S )([A-Z]{2,}(?: [A-Z]{2,}){0,2}):(?=\s)")

Label = Tuple[int, int, str, bool, bool]  # start, end of its line, name, at line start, speech follows


def _region(start: int, end: int, reason: str, parts: List[Spot] = ()) -> Spot:  # type: ignore[assignment]
    region = spot(start, end, LAYOUT, NAME, f"region: {reason}")
    region["parts"] = [_part(p) for p in parts]
    return region


def _part(s: Spot) -> Dict[str, Any]:
    return {"start": s["start"], "end": s["end"], "reason": s["reason"]}


def is_region(s: Spot) -> bool:
    return s["kind"] == LAYOUT and s["reason"].startswith("region:")


def group(spots: List[Spot]) -> List[Spot]:
    """``spots`` with close layout clusters made into one region spot each (see the module notes).
    No absorption or merge grows a region past ``REGION_MAX``; what doesn't fit stays separate."""
    others = [s for s in spots if s["kind"] != LAYOUT]
    layout = sorted((s for s in spots if s["kind"] == LAYOUT), key=lambda s: (s["start"], s["end"]))
    regions = [dict(s) for s in layout if is_region(s)]
    for r in regions:
        r.setdefault("parts", [])

    plain = []
    for s in (s for s in layout if not is_region(s)):
        home = next((r for r in regions if s["start"] < r["end"] and r["start"] < s["end"]
                     and _fits(r, s["start"], s["end"])), None)
        if home is None:
            plain.append(s)
        else:
            home["start"], home["end"] = min(home["start"], s["start"]), max(home["end"], s["end"])
            home["parts"].append(_part(s))  # type: ignore[union-attr]

    clusters: List[List[Spot]] = []
    for s in plain:
        last = clusters[-1] if clusters else []
        if (last and s["start"] - max(c["end"] for c in last) <= CLUSTER_GAP
                and max(s["end"], *(c["end"] for c in last)) - last[0]["start"] <= REGION_MAX):
            clusters[-1].append(s)
        else:
            clusters.append([s])
    for cluster in clusters:
        if len(cluster) < CLUSTER_MIN:
            others.extend(cluster)
            continue
        kinds = ", ".join(dict.fromkeys(c["reason"].split(":")[0] for c in cluster))
        regions.append(_region(cluster[0]["start"], max(c["end"] for c in cluster),
                               f"{len(cluster)} layout spots close together ({kinds})", cluster))  # type: ignore[arg-type]

    merged: List[Dict[str, Any]] = []
    for r in sorted(regions, key=lambda s: s["start"]):
        if merged and r["start"] < merged[-1]["end"] and _fits(merged[-1], r["start"], r["end"]):
            merged[-1]["end"] = max(merged[-1]["end"], r["end"])
            merged[-1]["parts"] += r["parts"]
        elif merged and r["start"] < merged[-1]["end"]:
            if r["end"] > merged[-1]["end"]:  # too big to merge: trim, so picture pieces don't overlap
                r["start"] = merged[-1]["end"]
                merged.append(r)
            else:
                merged[-1]["parts"] += r["parts"]  # wholly inside the one before
        else:
            merged.append(r)
    return sorted(others + merged, key=lambda s: (s["start"], s["end"]))  # type: ignore[operator]


def _fits(region: Dict[str, Any], start: int, end: int) -> bool:
    """Whether ``region`` grown to cover ``start..end`` stays within ``REGION_MAX``."""
    return max(region["end"], end) - min(region["start"], start) <= REGION_MAX


def _labels(text: str) -> List[Label]:
    labels: List[Label] = []
    pos = 0
    for line in text.split("\n"):
        end = pos + len(line)
        if line.lstrip().startswith(("|", "<!--")):
            pos = end + 1
            continue  # tables and Echo's markers: a dialogue set out as a table is in order
        m = _LINE_LABEL.match(line)
        if m and m.group(1).lower() in NOT_SPEAKERS:
            m = None
        if m:
            labels.append((pos + m.start(1), end, m.group(1), True, bool(line[m.end():].strip())))
        for c in _CAPS_LABEL.finditer(line):
            if not m or c.start() >= m.end():
                labels.append((pos + c.start(1), end, c.group(1), False, bool(line[c.end():].strip())))
        pos = end + 1
    return sorted(labels)


def _disorder(text: str, area: List[Label]) -> str:
    names = [label[2] for label in area]
    if any(not at_start for _, _, _, at_start, _ in area):
        return "speaker labels in the middle of a line (two columns read across)"
    for a, b in zip(area, area[1:], strict=False):
        if not a[4] and not text[a[1]:b[0]].strip():
            return "speaker labels parted from their lines"
    for i in range(len(names) - SAME_NAME_RUN + 1):
        window = names[i:i + SAME_NAME_RUN]
        if len(set(window)) == 1 and sum(n != window[0] for n in names) >= 2:
            return f"one speaker {SAME_NAME_RUN} times in a row (columns read one after the other)"
    return ""


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Region spots for speaker-label scripts read in the wrong order. ``context`` is unused."""
    areas: List[List[Label]] = []
    for label in _labels(text or ""):
        if areas and label[0] - areas[-1][-1][1] <= SCRIPT_GAP:
            areas[-1].append(label)
        else:
            areas.append([label])
    spots = []
    for area in areas:
        # A caps label in the middle of a line counts only for a name that also starts a line here
        # ("NOTE: this was 1990", "the BBC: they called" are not speakers).
        starters = {label[2] for label in area if label[3]}
        area = [label for label in area if label[3] or label[2] in starters]
        names = {label[2] for label in area}
        if len(area) < SCRIPT_MIN_LABELS or len(names) < 2:
            continue
        reason = _disorder(text, area)
        if reason:
            spots.append(_region(area[0][0] - _prefix(text, area[0][0]), max(a[1] for a in area), reason))
    return spots


def _prefix(text: str, at: int) -> int:
    """Length of the markdown marker (``## ``, ``- ``, ``**``) before a label at a line start."""
    line_start = text.rfind("\n", 0, at) + 1
    return at - line_start if not text[line_start:at].strip(" #-*+") else 0
