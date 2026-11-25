"""Score the layout fixing (no Claude) on a scan with a known answer.

    backend/.venv/bin/python backend/scripts/score_layout_fix.py --truth T.md --ocr O.md --pdf scan.pdf [--pages 3-9]

Runs ``find_chapter`` on the OCR text, decides every layout spot with ``layout_fix.decide`` (a region's
parts one by one), applies the accepted edits the way the fix step does (text order, overlapping ranges
skipped, last block first), then scores with ``score_finding``'s answer key twice: truth vs OCR (before)
and truth vs the fixed text (after).

Per error type: before, after, fixed (gone), left, and new errors made (in "after", no counterpart in
"before"). Counterparts are matched by signature, because the answer key gives spans in the OCR side
only: a word error by (what, truth words, OCR words) and a layout error by its kind plus the words
around its span. Layout edits never change words, so a word error in "after" beyond the count in
"before" is new; a layout error whose neighbouring words are not found in "before" is new.

The answer key never reports a truth paragraph break that the fixed text lost, so this script checks the
applied edits itself (``damage``): a ``join`` / ``join_heading`` / ``to_list`` / ``plain`` (join_prev) edit
removes block boundaries; each one where the truth has a block boundary (the words on both sides map to
different truth blocks) is a new ``layout merged`` error. After a ``reorder`` / ``move``, each boundary
inside the changed run whose words map to truth blocks out of order (next block earlier than the
previous, or more than one block further) is a new ``layout misordered`` error. Words with no match in
the truth are skipped (no judgement possible).
"""
import argparse
import os
import re
import sys
import difflib
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.finding.align import text_words  # noqa: E402
from app.services.finding.chapter import find_chapter  # noqa: E402
from app.services.finding.spots import blocks_with_spans  # noqa: E402
from app.services.fixing import layout_fix  # noqa: E402
from app.services.fixing.page_layout import chapter_layout  # noqa: E402
from app.services.quality_check import split_blocks  # noqa: E402
from scripts.score_finding import answer_key, parse_pages, snippet, tokens  # noqa: E402

CONTEXT = 3  # words on each side of a layout error that identify it


def _words(s: str) -> Tuple[str, ...]:
    return tuple(re.sub(r"[^\w']", "", w).lower() for w in s.split() if re.sub(r"[^\w']", "", w))


def signature(error: Dict[str, Any], text: str) -> Tuple:
    """What identifies an error across the two texts (see the module doc)."""
    if error["kind"] == "word":
        return ("word", error["what"], _words(error["truth"]), _words(error["ocr"]))
    start, end = error["start"], error["end"]
    before, after = _words(text[:start])[-CONTEXT:], _words(text[end:])[:CONTEXT]
    inside = _words(text[start:end])[:CONTEXT] if error["what"] != "split" else ()
    return ("layout", error["what"], before, inside, after)


def compare(before: List[Dict[str, Any]], before_text: str, after: List[Dict[str, Any]], after_text: str
            ) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Per ``(kind, what)``: before, after, fixed, left, and the ``new`` errors (those of ``after``)."""
    keys = {(e["kind"], e["what"]) for e in before + after}
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key in sorted(keys):
        b = [e for e in before if (e["kind"], e["what"]) == key]
        a = [e for e in after if (e["kind"], e["what"]) == key]
        pool = Counter(signature(e, before_text) for e in b)
        new, left = [], 0
        for e in a:
            sig = signature(e, after_text)
            if pool[sig] > 0:
                pool[sig] -= 1
                left += 1
            else:
                new.append(e)
        out[key] = {"before": len(b), "after": len(a), "fixed": len(b) - left, "left": left, "new": new}
    return out


def _to_truth(truth: str, text: str):
    """Truth tokens, ``text`` tokens, and ``text`` token number -> truth token number (equal / same-length replace)."""
    tt, _ = tokens(truth)
    ot, _ = tokens(text)
    ops = difflib.SequenceMatcher(None, [t.norm for t in tt], [t.norm for t in ot], autojunk=False).get_opcodes()
    to_truth: Dict[int, int] = {}
    for op, a, b, c, d in ops:
        if op == "equal" or (op == "replace" and b - a == d - c):
            to_truth.update({c + n: a + n for n in range(d - c)})
    return tt, ot, to_truth


def _edge(ot, to_truth, block: int, last: bool) -> Optional[int]:
    """Truth token number of the last (first) matched word of ``text`` block ``block``."""
    nums = [n for n, t in enumerate(ot) if t.block == block and n in to_truth]
    return to_truth[nums[-1] if last else nums[0]] if nums else None


def damage(truth: str, ocr: str, fixed: str, accepted: List[Dict[str, Any]],
           stats: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """New errors the answer key cannot see (see the module doc), as error dicts on the fixed text.

    ``stats`` (if given) gets ``checked`` and ``skipped`` (a boundary whose blocks have no truth match, so
    no judgement was possible), so a run that skips most boundaries is not read as "no damage"."""
    stats = stats if stats is not None else {}
    stats.setdefault("checked", 0)
    stats.setdefault("skipped", 0)
    tt, ot, to_truth = _to_truth(truth, ocr)
    ft, fo, f_to_truth = _to_truth(truth, fixed)
    f_blocks = list(blocks_with_spans(fixed))
    found = []
    for r in accepted:
        edit = r["edit"]
        op, first, last = edit["op"], edit["first"], edit["last"]
        bounds: List[Tuple[int, int]] = []
        if op in ("join", "join_heading", "to_list"):
            bounds = [(b, b + 1) for b in range(first, last)]
        elif op == "plain" and edit.get("join_prev"):
            bounds = [(first - 1, first)]
        for a, b in bounds:
            x, y = _edge(ot, to_truth, a, True), _edge(ot, to_truth, b, False)
            if x is None or y is None:
                stats["skipped"] += 1
                continue
            stats["checked"] += 1
            if tt[x].block != tt[y].block:
                found.append(("merged", r))
                break
        if op in ("reorder", "move"):
            for k in range(r["new_lo"] - 1, r["new_lo"] + r["new_len"]):
                if k < 0 or k + 1 >= len(f_blocks):
                    continue
                x, y = _edge(fo, f_to_truth, k, True), _edge(fo, f_to_truth, k + 1, False)
                if x is None or y is None:
                    stats["skipped"] += 1
                    continue
                stats["checked"] += 1
                if not 0 <= tt[y].block - tt[x].block <= 1:
                    found.append(("misordered", r))
                    break
    errors = []
    for what, r in found:
        start, end, _ = f_blocks[min(r["new_lo"], len(f_blocks) - 1)]
        errors.append({"kind": "layout", "what": what, "start": start, "end": end,
                       "window": (start, end), "truth": "", "ocr": ""})
    return errors


def decisions_for(spots: List[Dict[str, Any]], text: str, layout) -> List[Dict[str, Any]]:
    """One row per decided spot (a region's parts each): ``kind``, ``status``, ``reason``, ``edit``, ``spot``."""
    rows = []
    for spot in spots:
        if not layout_fix.is_layout_spot(spot):
            continue
        kinds = [k for k in layout_fix.spot_kinds(spot) if k in layout_fix.HANDLED]
        if "region" in layout_fix.spot_kinds(spot):
            parts = layout_fix.decide_region(spot, text, layout)
            labels = [p["reason"].split(":", 1)[0].strip() for p in spot.get("parts") or []]
            for k, d in enumerate(parts):
                rows.append({"kind": labels[k] if k < len(labels) else "unknown", "spot": spot, **d})
        else:
            d = layout_fix.decide(spot, text, layout)
            rows.append({"kind": "+".join(kinds) or "other", "spot": spot, **d})
    return rows


def apply_rows(text: str, rows: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """The fixed text, and the accepted rows (each with ``new_lo`` / ``new_len``: its place in the fixed blocks).
    Rows that overlap an earlier one or do not fit get ``status`` "unsure" / "skipped"."""
    blocks = split_blocks(text)
    ranged = []
    for r in rows:
        if r["status"] != "fixed" or not r.get("edit"):
            continue
        try:
            lo, hi, new = layout_fix.apply_edit(blocks, r["edit"])
        except ValueError:
            r["status"], r["reason"] = "skipped", "the text changed here"
            continue
        ranged.append((lo, hi, new, r))
    accepted, top = [], -1
    for lo, hi, new, r in sorted(ranged, key=lambda x: (x[0], x[1])):
        if lo <= top:
            r["status"], r["reason"] = "unsure", "overlaps another fix"
            continue
        top = max(top, hi)
        accepted.append((lo, hi, new, r))
    shift = 0
    for lo, hi, new, r in accepted:
        r["new_lo"], r["new_len"] = lo + shift, len(new)
        shift += len(new) - (hi - lo + 1)
    for lo, hi, new, _ in sorted(accepted, key=lambda x: x[0], reverse=True):
        blocks[lo:hi + 1] = new
    return "\n\n".join(blocks), [x[3] for x in accepted]


def _block_of(text: str, offset: int) -> int:
    n = 0
    for n, (s, e, _) in enumerate(blocks_with_spans(text)):  # noqa: B007
        if offset < e:
            return n
    return n


def run(truth: str, ocr: str, pdf: str, pages: Optional[List[int]] = None) -> Dict[str, Any]:
    pages = pages or parse_pages(None, pdf)
    spots = find_chapter(ocr, pdf, pages)["spots"]
    layout = chapter_layout(ocr, pdf, pages)
    rows = decisions_for(spots, ocr, layout)
    fixed, accepted = apply_rows(ocr, rows)
    before, after = answer_key(truth, ocr), answer_key(truth, fixed)
    stats: Dict[str, int] = {}
    after = sorted(after + damage(truth, ocr, fixed, accepted, stats), key=lambda e: (e["start"], e["end"]))
    return {"rows": rows, "accepted": accepted, "fixed": fixed, "before": before, "after": after,
            "table": compare(before, ocr, after, fixed), "words": (len(text_words(ocr)), len(text_words(fixed))), "boundaries": stats}


def report(res: Dict[str, Any], ocr: str) -> None:
    print("errors by type (before -> after)")
    print(f"  {'type':<16} {'before':>6} {'after':>6} {'fixed':>6} {'left':>6} {'NEW':>5}")
    totals = {"layout": [0] * 5, "word": [0] * 5}
    for (kind, what), r in res["table"].items():
        vals = [r["before"], r["after"], r["fixed"], r["left"], len(r["new"])]
        print(f"  {kind + ' ' + what:<16} " + " ".join(f"{v:>6}" for v in vals))
        totals[kind] = [x + y for x, y in zip(totals[kind], vals, strict=True)]
    for kind, v in totals.items():
        print(f"  {kind + ' TOTAL':<16} " + " ".join(f"{x:>6}" for x in v))
    print(f"\nword errors before {totals['word'][0]} -> after {totals['word'][1]}; "
          f"text words before {res['words'][0]} -> after {res['words'][1]}")
    b = res["boundaries"]
    print(f"boundaries checked {b['checked']} / skipped (no truth match) {b['skipped']}")
    print("\ndecisions per kind (fixed / kept / unsure / skipped)")
    by: Dict[str, Counter] = {}
    reasons: Counter = Counter()
    for r in res["rows"]:
        by.setdefault(r["kind"], Counter())[r["status"]] += 1
        if r["status"] == "unsure":
            reasons[(r["kind"], r["reason"])] += 1
    for kind, c in sorted(by.items()):
        print(f"  {kind:<18} fixed {c['fixed']:>3}  kept {c['kept']:>3}  unsure {c['unsure']:>3}  skipped {c['skipped']:>3}")
    print("unsure reasons")
    for (kind, reason), n in sorted(reasons.items()):
        print(f"  {n:>3}  {kind}: {reason}")
    new = [(k, e) for k, r in res["table"].items() for e in r["new"]]
    print(f"\nnew errors made: {len(new)}")
    for (kind, what), e in new:
        block = _block_of(res["fixed"], e["start"])
        cause = [a for a in res["accepted"] if a["new_lo"] - 1 <= block <= a["new_lo"] + a["new_len"]]
        why = "; ".join(f"{a['kind']} {a['edit']['op']} ({a['reason']})" for a in cause) or "no edit nearby"
        print(f"  {kind} {what}: {snippet(res['fixed'], e['start'], e['end'])}   <- {why}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--truth", required=True)
    parser.add_argument("--ocr", required=True)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--pages", help="the chapter's pages in the PDF, e.g. 3-9 (default: all)")
    args = parser.parse_args(argv)
    with open(args.truth, encoding="utf-8") as f:
        truth = f.read()
    with open(args.ocr, encoding="utf-8") as f:
        ocr = f.read()
    pages = parse_pages(args.pages, args.pdf)
    report(run(truth, ocr, args.pdf, pages), ocr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
