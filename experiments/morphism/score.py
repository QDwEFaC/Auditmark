"""Сверка находок с эталоном: пропуск и лишняя находка оба ломают прогон."""

from __future__ import annotations

import re

from experiments.morphism.gold import EXPECT


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def covers(finding: dict, expect: dict) -> bool:
    if finding["rule"] != expect["rule"]:
        return False
    for key, value in expect["key"].items():
        if finding["key"].get(key) != value:
            return False
    return True


def quote_grounded(finding: dict, corpus: str) -> bool:
    quote = _flat(finding.get("quote") or "")
    if len(quote) < 8:
        return False
    return quote[:120] in _flat(corpus)


def score_one(bundle_id: str, findings: list[dict], corpus: str, expects: list[dict] | None = None) -> dict:
    if expects is None:
        expects = EXPECT[bundle_id]
    used = set()
    matched = []
    unexpected = []
    for finding in findings:
        if not quote_grounded(finding, corpus):
            unexpected.append({**finding, "why": "quote"})
            continue
        hit = None
        for index, expect in enumerate(expects):
            if index in used:
                continue
            if covers(finding, expect):
                hit = index
                break
        if hit is None:
            unexpected.append(finding)
        else:
            used.add(hit)
            matched.append(expects[hit]["id"])
    missed = [expect["id"] for index, expect in enumerate(expects) if index not in used]
    return {
        "id": bundle_id,
        "matched": matched,
        "missed": missed,
        "unexpected": unexpected,
        "findings": len(findings),
    }


def clean(rows: list[dict]) -> bool:
    return all(not row["missed"] and not row["unexpected"] for row in rows)
