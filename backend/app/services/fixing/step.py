"""The ``fix`` step's work: every spot of the find sidecar goes through proof-or-guess, the blind check
and the per-page picture batches; the decided corrections are then applied (``apply`` callback, which
goes through the fix store so Undo works) and everything is logged in ``<book>_<chapter>.fixes-log.json``.

Order: layer 1 for all non-page spots (a batch of up to ``BATCH`` per Claude call), blind checks,
per-page picture batches (page spots and every spot routed to the picture), then apply, last spot
first (so offsets of earlier spots in the same block stay valid). A usage-limit or sign-in error stops
at once: what is decided so far is applied and logged, the rest is "skipped", then the error is raised.
"""
import json
import os
from typing import Any, Callable, Dict, List, Optional

from app.services.finding.chapter import text_hash
from app.services.fixing import batching, decide
from app.services.fixing.pieces import piece_for

FIX_VERSION = 1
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


def _clip(s: str, n: int, tail: bool = False) -> str:
    return (s[-n:] if tail else s[:n])


def run_fix(*, text: str, spots: List[Dict[str, Any]], pdf_path: str, pages: List[int], guide: Dict[str, Any],
            llm: Any, apply: Callable[[int, int, str, str], Optional[bool]], save_log: Callable[[Dict[str, Any]], Any],
            rules: str, add_usage: Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]],
            prior: Optional[List[Dict[str, Any]]] = None) -> None:
    """``apply(start, end, wrong, right)`` returns True (done), False (not found exactly once) or None
    (the agent lost the book: stop, write nothing). ``save_log`` gets the log dict. Raises Claude's error
    after applying and logging what was decided before it. ``prior`` is the spots of an unfinished earlier
    log of the same sidecar: spots it already settled are not asked again."""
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

    def settle(i: int, status: str, layer: Optional[str], reason: str = "", **fields: Any) -> None:
        recs[i].update(status=status, layer=layer, **fields)
        if reason:
            recs[i]["reason"] = reason

    def route(i: int, prop: Dict[str, Any]) -> None:
        recs[i].update(wrong=prop.get("wrong") or "", right=prop.get("right") or "", proof=prop.get("proof") or "")
        if prop.get("blocked"):
            settle(i, "unsure", "1", "Claude's content filter blocked this spot")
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
        ordinary = [i for i, s in enumerate(spots) if s.get("page") is None and i not in settled]
        picture = [i for i, s in enumerate(spots) if s.get("page") is not None and i not in settled]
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
                settle(i, "unsure", "blind", "Claude's content filter blocked the blind check")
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
        for batch in batching.plan_pages(pieces, pdf_path):
            items = [{"id": sid, "text": around(text, spots[int(sid)]["start"], spots[int(sid)]["end"])}
                     for sid in batch["ids"]]
            replies, used = llm.from_picture_batch(items, batch["images"], guide)
            add_usage(usage, used)
            for sid in batch["ids"]:
                answers_by_spot.setdefault(int(sid), []).append(replies.get(sid) or {"unclear": True})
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
                settle(i, "unsure", "2", "Claude's content filter blocked the picture" if blocked
                       else "the picture did not settle it")
    except Exception as e:  # usage limit, not signed in, ...: stop now, keep what is decided
        error = e

    # ---- apply, last spot first
    for i in sorted(todo, key=lambda n: (spots[n]["start"], spots[n]["end"]), reverse=True):
        try:
            done = apply(spots[i]["start"], spots[i]["end"], recs[i]["wrong"], recs[i]["right"])
        except Exception as e:  # the fix store failed: log what was done, then raise
            error = error or e
            break
        if done is None:
            return  # the agent lost the book: write nothing
        if done:
            recs[i]["status"] = "fixed"
        else:
            settle(i, "skipped", recs[i]["layer"], "the wrong words are not in the spot exactly once")
    for rec in recs:
        if rec["status"] is None:
            rec["status"] = "skipped"
            rec["reason"] = f"stopped: {error}" if error else "no decision"
            rec["retry"] = bool(error)
    save_log({"version": FIX_VERSION, "text_hash_before": text_hash(text), "rules": rules, "complete": error is None, "spots": recs,
              "usage_total": usage, "calls": usage.get("calls", 0)})
    if error is not None:
        raise error
