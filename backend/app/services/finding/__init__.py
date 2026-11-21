"""Finding: detectors that mark suspect spots in chapter markdown (wrong words, broken layout).

Every detector is ``find(text, context) -> List[Spot]``. ``context`` is a dict that can carry
the PDF path and pages for detectors that look at the page pictures; text-only detectors
ignore it. ``DETECTORS`` maps each detector's name to its function.
"""
from typing import Any, Callable, Dict, List, Optional

from app.services.finding import layout_rules, text_rules
from app.services.finding.spots import LAYOUT, WORD, Spot, combine

Detector = Callable[[str, Dict[str, Any]], List[Spot]]

DETECTORS: Dict[str, Detector] = {
    text_rules.NAME: text_rules.find,
    layout_rules.NAME: layout_rules.find,
}


def find_all(text: str, context: Dict[str, Any], names: Optional[List[str]] = None) -> List[Spot]:
    """Spots from the named detectors (all by default), overlapping ones merged."""
    spots: List[Spot] = []
    for name in names or list(DETECTORS):
        spots.extend(DETECTORS[name](text, context))
    return combine(spots)


__all__ = ["DETECTORS", "LAYOUT", "WORD", "Detector", "Spot", "combine", "find_all"]
