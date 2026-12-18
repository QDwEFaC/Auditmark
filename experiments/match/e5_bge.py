"""Ансамбль E5 - BGE для сопоставления работ."""

from __future__ import annotations

from experiments.match import bge, e5

MODEL = f"{e5.MODEL} -> {bge.MODEL}"


def similarity(left: dict, right: dict) -> float:
    """Возвращает E5 cosine для общего runner."""
    return e5.similarity(left, right)


def run(
    items: list[dict],
    limits: dict,
    *,
    e5_runner=e5.run,
    bge_runner=bge.run,
) -> list[dict]:
    e5_alignments = e5_runner(items, limits)

    by_pair = {
        frozenset(alignment["item_ids"]): alignment
        for alignment in e5_alignments
        if len(alignment["item_ids"]) == 2
    }

    pairs = []
    for left in items:
        if left.get("document_id") == "report":
            continue

        for right in items:
            if right.get("document_id") != "report":
                continue

            pairs.append((left, right))

    unresolved = []
    for left, right in pairs:
        pair = frozenset((left["item_id"], right["item_id"]))
        existing = by_pair.get(pair)

        if existing is None or existing["relation"] == "uncertain":
            unresolved.append((left, right))

    if not unresolved:
        return e5_alignments

    bge_items = [
        item
        for pair in unresolved
        for item in pair
    ]
    bge_alignments = bge_runner(_unique_items(bge_items), limits)

    bge_by_pair = {
        frozenset(alignment["item_ids"]): alignment
        for alignment in bge_alignments
        if len(alignment["item_ids"]) == 2
    }

    result = []
    handled = set()

    for alignment in e5_alignments:
        ids = frozenset(alignment["item_ids"])

        if len(ids) != 2 or alignment["relation"] != "uncertain":
            result.append(alignment)
            if len(ids) == 2:
                handled.add(ids)
            continue

        replacement = bge_by_pair.get(ids)

        if replacement is None:
            result.append(alignment)
        elif replacement["relation"] == "same_work":
            result.append(_copy_alignment(replacement))
        else:
            result.append(
                _uncertain(
                    ids,
                    replacement.get("score", alignment["score"]),
                )
            )

        handled.add(ids)

    for left, right in unresolved:
        ids = frozenset((left["item_id"], right["item_id"]))

        if ids in handled:
            continue

        replacement = bge_by_pair.get(ids)

        if replacement is not None:
            result.append(_copy_alignment(replacement))
        else:
            result.append(_uncertain(ids, 0.0))

        handled.add(ids)

    return result


def _unique_items(items: list[dict]) -> list[dict]:
    found = {}

    for item in items:
        found[item["item_id"]] = item

    return list(found.values())


def _copy_alignment(alignment: dict) -> dict:
    copied = dict(alignment)
    copied["alignment_id"] = f"e5-bge-{alignment['alignment_id']}"
    return copied


def _uncertain(ids: frozenset[str], score: float) -> dict:
    return {
        "alignment_id": "e5-bge-uncertain-" + "-".join(sorted(ids)),
        "relation": "uncertain",
        "item_ids": sorted(ids),
        "score": round(float(score), 4),
        "note": (
            "E5 не подтвердил пару, BGE также не подтвердил совпадение."
        ),
        "field_mismatches": [],
    }