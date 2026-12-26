"""The ``fix`` step's work: every spot of the find sidecar goes through proof-or-guess, the blind check
and the per-page picture batches; the decided corrections are then applied (``apply`` callback, which
goes through the fix store so Undo works) and everything is logged in ``<book>_<chapter>.fixes-log.json``.

Order: layer 1 for all non-page spots (a batch of up to ``BATCH`` per Claude call), blind checks,
per-page picture batches (page spots and every spot routed to the picture), then apply, last spot
first (so offsets of earlier spots in the same block stay valid). A usage-limit or sign-in error stops
at once: what is decided so far is applied and logged, the rest is "skipped", then the error is raised.
"""
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.services.finding.chapter import text_hash
from app.services.fixing import batching, decide, layout_fix
from app.services.fixing.pieces import piece_for
from app.services.quality_check import split_blocks

logger = logging.getLogger(__name__)

# A bump alone re-runs nothing: a chapter is fixed again only when its fix log is checked (rules change,
# retry) and found not current; the old log then no longer counts as done.
FIX_VERSION = 2
BATCH = 12
CONTEXT_CHARS = 300
SUSPECT_CHARS = 400
AROUND_WORDS = 15
SPOT_WORDS = 50


def log_path(cache_dir: str, book_id: str, chapter_id: str) -> str:
    return os.path.join(cache_dir, f"{book_id}_{chapter_id}.fixes-log.json")


def read_log(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def log_is_current(log: Optional[Dict[str, Any]], sidecar_hash: Optional[str], rules: Optional[str]) -> bool:
    return (bool(log) and log.get("version") == FIX_VERSION and log.get("complete") is True
            and log.get("text_hash_before") == sidecar_hash
            and log.get("rules") == (rules or ""))


def write_log(path: str, data: Dict[str, Any]) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def around(text: str, start: int, end: int) -> str:
    """The spot's words with a few words each side (at most about 80 words), for a picture call."""
    words = text[start:end].split()
    if len(words) > SPOT_WORDS:
        half = SPOT_WORDS // 2
        words = words[:half] + ["..."] + words[-half:]
    before = text[max(0, start - 200):start].split()[-AROUND_WORDS:]
    after = text[end:end + 200].split()[:AROUND_WORDS]
    return " ".join(before + [">>"] + words + ["<<"] + after)


UNREADABLE = "\ufffd"
REACH = 40  # how far past an unreadable spot Claude's quoted wrong text may reach


def _answer_span(text: str, spot: Dict[str, Any], wrong: str) -> Tuple[int, int]:
    """Where to apply ``wrong``: the spot itself, or, for an unreadable spot whose quoted wrong text reaches a
    little past it ("𝑚 = 2\ufffd" for "2\ufffd"), the one place near the spot where that text covers it."""
    start, end = spot["start"], spot["end"]
    if not wrong or text[start:end].count(wrong) == 1 or UNREADABLE not in text[start:end]:
        return start, end
    lo = max(0, start - REACH)
    window = text[lo:end + REACH]
    hits = [lo + m.start() for m in re.finditer(re.escape(wrong), window)]
    covering = [h for h in hits if h <= start and end <= h + len(wrong)] or [h for h in hits if h < end and start < h + len(wrong)]
    if len(hits) == 1 and covering:
        return covering[0], covering[0] + len(wrong)
    return start, end


def _clip(s: str, n: int, tail: bool = False) -> str:
    return (s[-n:] if tail else s[:n])


def _layout_fix_id(start: int, end: int) -> str:
    return f"layout-{start}-{end}"


def _decide_layout(text: str, spots: List[Dict[str, Any]], recs: List[Dict[str, Any]], ids: List[int],
                   layout: Optional[Callable[[], List[Any]]], edits: List[Tuple[int, Optional[int], Dict[str, Any]]],
                   reordered: List[Tuple[int, int, int]]) -> None:
    """Decides every layout spot from the page (no Claude). Fills ``recs``; fixed decisions go to ``edits``."""
    if not ids:
        return
    evidence: Optional[List[Any]] = None
    failure = ""
    try:
        evidence = layout() if layout is not None else None
    except Exception as exc:
        logger.warning("Layout evidence could not be built", exc_info=True)
        evidence = None
        failure = type(exc).__name__
    for i in ids:
        spot, rec = spots[i], recs[i]
        rec["layer"] = "layout"
        if evidence is None:
            rec.update(status="unsure", reason=f"the page could not be read ({failure})" if failure else "the page could not be read")
            continue
        if "region" in layout_fix.spot_kinds(spot):
            decisions = layout_fix.decide_region(spot, text, evidence)
            # a part that is to be fixed stays "pending" until its edit is applied
            rec["parts"] = [{"status": "pending" if d["status"] == "fixed" and d.get("edit") else d["status"],
                             "reason": d["reason"]} for d in decisions]
            for k, d in enumerate(decisions):
                if d["status"] == "fixed" and d.get("edit"):
                    edits.append((i, k, d["edit"]))
            rec["reason"] = "; ".join(sorted({d["reason"] for d in decisions}))
            _region_status(rec)
            continue
        d = layout_fix.decide(spot, text, evidence)
        rec.update(status=None if d["status"] == "fixed" and d.get("edit") else d["status"], reason=d["reason"])
        if d["status"] == "fixed" and d.get("edit"):  # "fixed" only once applied
            edits.append((i, None, d["edit"]))
            if d["edit"]["op"] == "reorder" and spot.get("page"):
                reordered.append((spot["start"], spot["end"], i))


def _region_status(rec: Dict[str, Any]) -> None:
    """A region's status from its parts: fixed if any is, ``None`` while one is still pending."""
    statuses = {p["status"] for p in rec["parts"]}
    if "fixed" in statuses:
        rec["status"] = "fixed"
    elif "pending" in statuses:
        rec["status"] = None
    else:
        rec["status"] = "unsure" if "unsure" in statuses else ("kept" if "kept" in statuses else "skipped")


def _apply_layout(text: str, recs: List[Dict[str, Any]], spots: List[Dict[str, Any]],
                  edits: List[Tuple[int, Optional[int], Dict[str, Any]]],
                  apply_edit: Callable[[Dict[str, Any], str], Optional[bool]]) -> Optional[bool]:
    """Applies the accepted layout edits, last block first. ``None``: the agent lost the book."""
    blocks = split_blocks(text)
    ranged: List[Tuple[int, int, int, Optional[int], Dict[str, Any]]] = []
    for i, k, edit in edits:
        try:
            lo, hi, _ = layout_fix.apply_edit(blocks, edit)
        except ValueError as exc:
            _mark(recs[i], k, "skipped", f"refused: {exc}")
            continue
        ranged.append((lo, hi, i, k, edit))
    accepted = []
    top = -1
    for lo, hi, i, k, edit in sorted(ranged, key=lambda r: (r[0], r[1])):
        if lo <= top:
            _mark(recs[i], k, "unsure", "overlaps another fix")
            continue
        top = max(top, hi)
        accepted.append((lo, hi, i, k, edit))
    for _lo, _hi, i, k, edit in sorted(accepted, key=lambda r: r[0], reverse=True):
        part = spots[i] if k is None else spots[i]["parts"][k]
        done = apply_edit(edit, _layout_fix_id(part["start"], part["end"]))
        if done is None:
            return None
        if done:
            _mark(recs[i], k, "fixed", recs[i]["reason"] if k is None else recs[i]["parts"][k]["reason"])
        else:
            _mark(recs[i], k, "skipped", "the text changed here")
    return True


def _mark(rec: Dict[str, Any], part: Optional[int], status: str, reason: str) -> None:
    """Sets a layout record's status (a region part's, then the region's from its parts)."""
    if part is None:
        rec.update(status=status, reason=reason)
        return
    rec["parts"][part] = {"status": status, "reason": reason}
    _region_status(rec)
    if rec["status"] != "fixed":
        rec["reason"] = "; ".join(sorted({p["reason"] for p in rec["parts"]}))


LAYOUT_VERSION = 1


def layout_log_path(cache_dir: str, book_id: str, chapter_id: str) -> str:
    return os.path.join(cache_dir, f"{book_id}_{chapter_id}.layout-log.json")


def run_layout(*, text: str, spots: List[Dict[str, Any]], layout: Callable[[], List[Any]],
               apply_edit: Callable[[Dict[str, Any], str], Optional[bool]]) -> Optional[List[Dict[str, Any]]]:
    """The free ``layout`` step's work: decides the layout spots from the page and applies the fixed
    ones (no Claude). Returns one record per layout spot, or ``None`` when the agent lost the book."""
    lspots = [s for s in spots if layout_fix.is_layout_spot(s)]
    recs = [{"start": s["start"], "end": s["end"], "detector": s.get("detector", ""), "status": None,
             "layer": "layout", "reason": s.get("reason", "")} for s in lspots]
    edits: List[Tuple[int, Optional[int], Dict[str, Any]]] = []
    _decide_layout(text, lspots, recs, list(range(len(lspots))), layout, edits, [])
    if _apply_layout(text, recs, lspots, edits, apply_edit) is None:
        return None
    for rec in recs:
        if rec["status"] is None:
            rec.update(status="skipped", reason="not applied")
    return recs


def run_fix(*, text: str, spots: List[Dict[str, Any]], pdf_path: str, pages: List[int], guide: Dict[str, Any],
            llm: Any, apply: Callable[[int, int, str, str], Optional[bool]], save_log: Callable[[Dict[str, Any]], Any],
            rules: str, add_usage: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]],
            apply_edit: Callable[[Dict[str, Any], str], Optional[bool]],
            layout: Optional[Callable[[], List[Any]]] = None,
            prior: Optional[List[Dict[str, Any]]] = None) -> None:
    """``apply(start, end, wrong, right)`` returns True (done), False (not found exactly once) or None
    (the agent lost the book: stop, write nothing). ``save_log`` gets the log dict. Raises Claude's error
    after applying and logging what was decided before it. ``prior`` is the spots of an unfinished earlier
    log of the same sidecar: spots it already settled are not asked again.

    Layout spots never go to Claude: ``layout()`` (called at most once, only if there are layout spots)
    gives the page evidence, ``layout_fix`` decides, and the accepted edits are applied after the word
    corrections, last block first, through ``apply_edit(edit, fix_id)`` (same True / False / None meaning)."""
    recs: List[Dict[str, Any]] = []
    for s in spots:
        recs.append({"start": s["start"], "end": s["end"], "detector": s.get("detector", ""), "status": None,
                     "layer": None, "wrong": "", "right": "", "proof": "", "reason": s.get("reason", "")})
    prior = prior if prior and len(prior) == len(spots) else []
    settled = {i for i, p in enumerate(prior) if p.get("status") and not p.get("retry")}
    for i in settled:
        recs[i] = dict(prior[i])
    usage: Dict[str, Any] = {}
    todo: Dict[int, bool] = {}  # spot index -> decided to apply
    picture: List[int] = []
    blind: Dict[int, Dict[str, Any]] = {}
    error: Optional[BaseException] = None
    layout_ids = [i for i, s in enumerate(spots) if i not in settled and layout_fix.is_layout_spot(s)]
    edits: List[Tuple[int, Optional[int], Dict[str, Any]]] = []  # (spot index, part index, edit)
    reordered: List[Tuple[int, int, int]] = []  # (start, end, spot index) of pages that get reordered
    try:
        _decide_layout(text, spots, recs, layout_ids, layout, edits, reordered)
    except Exception as e:  # never expected: the layout spots stay unsure
        for i in layout_ids:
            if recs[i]["status"] is None:
                recs[i].update(status="unsure", layer="layout", reason=f"layout decision failed: {e}")
    layout_set = set(layout_ids)
    held: List[int] = []

    def settle(i: int, status: str, layer: Optional[str], reason: str = "", **fields: Any) -> None:
        recs[i].update(status=status, layer=layer, **fields)
        if reason:
            recs[i]["reason"] = reason

    def route(i: int, prop: Dict[str, Any]) -> None:
        recs[i].update(wrong=prop.get("wrong") or "", right=prop.get("right") or "", proof=prop.get("proof") or "")
        if prop.get("blocked"):
            settle(i, "unsure", "1", "the AI's content filter blocked this spot")
            return
        outcome = decide.guess_check(prop, spots[i], guide, text)
        if outcome == decide.APPLY:
            todo[i] = True
            recs[i]["layer"] = "1"
        elif outcome == decide.KEEP:
            settle(i, "kept", "1", "the text is fine: " + str(prop.get("proof", "")))
        elif outcome == decide.BLIND:
            blind[i] = prop
        else:
            picture.append(i)

    try:
        for i, s in enumerate(spots):  # held back this round; settled below once the reorder landed (or not)
            if i not in settled and i not in layout_set and any(a <= s["start"] and s["end"] <= b for a, b, _ in reordered):
                held.append(i)
        done_early = set(held) | {i for i, r in enumerate(recs) if r["status"] is not None}
        # A spot holding U+FFFD (a glyph the PDF has no letter for) can only be read from the page itself.
        def needs_page(s: Dict[str, Any]) -> bool:
            return s.get("page") is not None or "\ufffd" in text[s["start"]:s["end"]]
        ordinary = [i for i, s in enumerate(spots) if not needs_page(s) and i not in settled and i not in layout_set and i not in done_early]
        picture = [i for i, s in enumerate(spots) if needs_page(s) and i not in settled and i not in layout_set and i not in done_early]
        # ---- layer 1
        known = {i: prior[i]["proposal"] for i in ordinary if prior and prior[i].get("proposal")}
        for i, prop in known.items():  # asked in an earlier run: decided again from the logged answer
            recs[i]["proposal"] = prop
            route(i, prop)
        ordinary = [i for i in ordinary if i not in known]
        for k in range(0, len(ordinary), BATCH):
            chunk = ordinary[k:k + BATCH]
            items = [{"id": str(i), "reason": spots[i].get("reason", ""),
                      "before": text[max(0, spots[i]["start"] - CONTEXT_CHARS):spots[i]["start"]],
                      "suspect": _clip(text[spots[i]["start"]:spots[i]["end"]], SUSPECT_CHARS),
                      "after": text[spots[i]["end"]:spots[i]["end"] + CONTEXT_CHARS]} for i in chunk]
            answers, used = llm.propose_batch(items, guide)
            add_usage(usage, used)
            for i in chunk:
                prop = answers.get(str(i)) or {}
                recs[i]["proposal"] = {k: prop.get(k) for k in ("wrong", "right", "proof", "alternatives", "sure", "blocked")}
                route(i, prop)
        # ---- blind checks
        for i, prop in blind.items():
            sentence = decide.sentence_with_blank(text, spots[i], prop["wrong"])
            word, used, status = llm.blind_check(sentence, guide)
            add_usage(usage, used)
            if status == "blocked":
                settle(i, "unsure", "blind", "the AI's content filter blocked the blind check")
            elif decide.blind_decision(prop["right"], word) == decide.APPLY:
                todo[i] = True
                recs[i]["layer"] = "blind"
            else:
                picture.append(i)
        # ---- pictures, one call per page
        answers_by_spot: Dict[int, List[Dict[str, Any]]] = {}
        pieces: Dict[str, Dict[str, Any]] = {}
        for i in sorted(set(picture)):
            piece = piece_for(spots[i], text, pdf_path, pages)
            if piece is None:
                settle(i, "unsure", "2", "no picture of the page could be cut for this spot")
            else:
                pieces[str(i)] = piece
        def ask(asked: Dict[str, Dict[str, Any]]) -> None:
            for batch in batching.plan_pages(asked, pdf_path):
                items = [{"id": sid, "text": around(text, spots[int(sid)]["start"], spots[int(sid)]["end"])}
                         for sid in batch["ids"]]
                replies, used = llm.from_picture_batch(items, batch["images"], guide)
                add_usage(usage, used)
                for sid in batch["ids"]:
                    answers_by_spot.setdefault(int(sid), []).append(replies.get(sid) or {"unclear": True})

        ask(pieces)
        # Claude is sometimes unsure of a clear picture on the first try; an unreadable character has no
        # other way to be read, so it is asked once more.
        again = {sid: piece for sid, piece in pieces.items()
                 if UNREADABLE in text[spots[int(sid)]["start"]:spots[int(sid)]["end"]]
                 and not any(decide.picture_outcome(r) == decide.APPLY or r.get("blocked")
                             for r in answers_by_spot.get(int(sid), []))}
        if again:
            ask(again)
        for i, replies in answers_by_spot.items():
            good = next((r for r in replies if decide.picture_outcome(r) == decide.APPLY), None)
            if good is not None:
                recs[i].update(wrong=good["wrong"].strip(), right=good["right"].strip(), layer="2")
                todo[i] = True
            elif any(r.get("sure") is True and not r.get("unclear") and str(r.get("wrong") or "").strip()
                     and str(r.get("wrong") or "").strip() == str(r.get("right") or "").strip() for r in replies):
                settle(i, "kept", "2", "the picture shows the text is right")
            else:
                blocked = any(r.get("blocked") for r in replies)
                settle(i, "unsure", "2", "the AI's content filter blocked the picture" if blocked
                       else "the picture did not settle it")
    except Exception as e:  # usage limit, not signed in, ...: stop now, keep what is decided
        error = e

    # ---- apply, last spot first
    stored_failed = False
    for i in sorted(todo, key=lambda n: (spots[n]["start"], spots[n]["end"]), reverse=True):
        try:
            start, end = _answer_span(text, spots[i], recs[i]["wrong"])
            done = apply(start, end, recs[i]["wrong"], recs[i]["right"])
        except Exception as e:  # the fix store failed: log what was done, then raise
            error = error or e
            stored_failed = True
            break
        if done is None:
            return  # the agent lost the book: write nothing
        if done:
            recs[i]["status"] = "fixed"
        else:
            settle(i, "skipped", recs[i]["layer"], "the wrong words are not in the spot exactly once")
    if not stored_failed:
        try:
            if _apply_layout(text, recs, spots, edits, apply_edit) is None:
                return  # the agent lost the book: write nothing
        except Exception as e:  # the fix store failed: log what was done, then raise
            error = error or e
    for i in held:
        landed = any(a <= spots[i]["start"] and spots[i]["end"] <= b and recs[n]["status"] == "fixed" for a, b, n in reordered)
        settle(i, "skipped", None, "inside a reordered page" if landed else "the page was not reordered")
        recs[i]["retry"] = not landed
    for rec in recs:
        if rec["status"] is None:
            rec["status"] = "skipped"
            rec["reason"] = f"stopped: {error}" if error else "no decision"
            rec["retry"] = bool(error)
    save_log({"version": FIX_VERSION, "text_hash_before": text_hash(text), "rules": rules, "complete": error is None, "spots": recs,
              "usage_total": usage, "calls": usage.get("calls", 0)})
    if error is not None:
        raise error
