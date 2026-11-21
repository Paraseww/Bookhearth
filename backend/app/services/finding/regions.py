"""Region spots: one ``layout`` spot for a jumbled area, so fixing sends one picture piece for it.

- ``group(spots)``: three or more layout spots (from any detector) close together
  (each within ``CLUSTER_GAP`` characters of the next) become one region spot that replaces them.
  Layout spots that overlap a region spot are absorbed into it. Word spots are kept as they are.
- ``find(text, context)`` (the ``regions`` detector): a speaker-label script (``NAME: ...`` lines, at
  least ``SCRIPT_MIN_LABELS`` labels and two names close together) that shows a sign of being read in the
  wrong order: a label in the middle of a line (two columns read across), two labels with no speech
  between them (labels parted from their lines), or one name ``SAME_NAME_RUN`` times in a row while
  another name speaks too (columns read one after the other). A well-ordered script is left alone.
"""
import re
from typing import Any, Dict, List, Tuple

from app.services.finding.spots import LAYOUT, Spot, spot

NAME = "regions"

CLUSTER_MIN = 3  # layout spots in a cluster...
CLUSTER_GAP = 400  # ...each at most this many characters (about one paragraph) after the previous one
SCRIPT_MIN_LABELS = 3  # speaker labels in a script area...
SCRIPT_GAP = 300  # ...each at most this many characters after the previous label's line
SAME_NAME_RUN = 3  # one speaker this many times in a row reads like a column read on its own

_NAME = r"[A-Z][A-Za-z'.-]*(?: [A-Z][A-Za-z'.-]*){0,2}"
_LINE_LABEL = re.compile(rf"^(?:#{{1,6}}\s+|[-*+]\s+)?(?:\*\*)?({_NAME})(?:\*\*)?:(?:\*\*)?(?=\s|$)")
_CAPS_LABEL = re.compile(r"(?<=\S )([A-Z]{2,}(?: [A-Z]{2,}){0,2}):(?=\s)")

Label = Tuple[int, int, str, bool, bool]  # start, end of its line, name, at line start, speech follows


def _region(start: int, end: int, reason: str) -> Spot:
    return spot(start, end, LAYOUT, NAME, f"region: {reason}")


def is_region(s: Spot) -> bool:
    return s["kind"] == LAYOUT and s["reason"].startswith("region:")


def group(spots: List[Spot]) -> List[Spot]:
    """``spots`` with close layout clusters made into one region spot each (see the module notes)."""
    others = [s for s in spots if s["kind"] != LAYOUT]
    layout = sorted((s for s in spots if s["kind"] == LAYOUT), key=lambda s: (s["start"], s["end"]))
    regions = [dict(s) for s in layout if is_region(s)]
    plain = [s for s in layout if not is_region(s)]

    clusters: List[List[Spot]] = []
    for s in plain:
        if clusters and s["start"] - max(c["end"] for c in clusters[-1]) <= CLUSTER_GAP:
            clusters[-1].append(s)
        else:
            clusters.append([s])
    kept = []
    for cluster in clusters:
        if len(cluster) < CLUSTER_MIN:
            kept.extend(cluster)
            continue
        kinds = ", ".join(dict.fromkeys(c["reason"].split(":")[0] for c in cluster))
        regions.append(_region(cluster[0]["start"], max(c["end"] for c in cluster),
                               f"{len(cluster)} layout spots close together ({kinds})"))  # type: ignore[arg-type]

    merged: List[Spot] = []
    for r in sorted(regions, key=lambda s: s["start"]):
        if merged and r["start"] <= merged[-1]["end"]:
            merged[-1]["end"] = max(merged[-1]["end"], r["end"])
        else:
            merged.append(r)  # type: ignore[arg-type]
    for s in kept:
        home = next((r for r in merged if s["start"] < r["end"] and r["start"] < s["end"]), None)
        if home is None:
            others.append(s)
        else:
            home["start"], home["end"] = min(home["start"], s["start"]), max(home["end"], s["end"])
    return sorted(others + merged, key=lambda s: (s["start"], s["end"]))


def _labels(text: str) -> List[Label]:
    labels: List[Label] = []
    pos = 0
    for line in text.split("\n"):
        end = pos + len(line)
        if line.lstrip().startswith(("|", "<!--")):
            pos = end + 1
            continue  # tables and Echo's markers: a dialogue set out as a table is in order
        m = _LINE_LABEL.match(line)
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
