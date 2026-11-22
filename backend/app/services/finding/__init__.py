"""Finding: detectors that mark suspect spots in chapter markdown (wrong words, broken layout).

Every detector is ``find(text, context) -> List[Spot]``. ``context`` is a dict that can carry
``{"pdf_path": str, "pages": [1-based chapter pages]}`` for the detectors that read the scanned
page pictures again (``ocr_confidence``, ``second_reader``); text-only detectors ignore it. ``DETECTORS`` maps each detector's name to its function.
"""
from typing import Any, Callable, Dict, List, Optional

from app.services.finding import ink_coverage, layout_rules, ocr_confidence, regions, second_reader, text_rules
from app.services.finding.spots import LAYOUT, WORD, Spot, combine

Detector = Callable[[str, Dict[str, Any]], List[Spot]]

DETECTORS: Dict[str, Detector] = {
    text_rules.NAME: text_rules.find,
    layout_rules.NAME: layout_rules.find,
    ocr_confidence.NAME: ocr_confidence.find,
    second_reader.NAME: second_reader.find,
    regions.NAME: regions.find,
    ink_coverage.NAME: ink_coverage.find,
}


# Run unless asked otherwise. ocr_confidence is opt-in: on the eval scans RapidOCR scored every
# real mistake 0.99-1.0, so it found nothing, while costing a full RapidOCR pass (~5 s per page).
DEFAULT_DETECTORS: List[str] = [name for name in DETECTORS if name != ocr_confidence.NAME]


def finish(spots: List[Spot]) -> List[Spot]:
    """All detectors' spots as the fixing step gets them: overlapping ones merged, and each jumbled
    area (close layout spots, a disordered script) made one region spot (``regions.group``)."""
    found = [s for s in spots if not regions.is_region(s)]
    return regions.group(combine(found) + [s for s in spots if regions.is_region(s)])


def find_all(text: str, context: Dict[str, Any], names: Optional[List[str]] = None) -> List[Spot]:
    """Spots from the named detectors (``DEFAULT_DETECTORS`` by default), as ``finish`` returns them."""
    spots: List[Spot] = []
    for name in names or DEFAULT_DETECTORS:
        spots.extend(DETECTORS[name](text, context))
    return finish(spots)


__all__ = ["DEFAULT_DETECTORS", "DETECTORS", "LAYOUT", "WORD", "Detector", "Spot", "combine", "find_all", "finish"]
