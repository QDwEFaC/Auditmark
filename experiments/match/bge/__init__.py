"""Сопоставление работ по номеру и оценке пары текстов BGE"""

import os
from collections import defaultdict
from functools import cache
from itertools import combinations, product

from ..texts import _mismatches, _number, _usable

MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
BATCH_SIZE = 16
_scores = {}


@cache
def _load():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    if torch.cuda.is_available():
        device = "cuda"
    elif torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"
    source = os.environ.get("BGE_MODEL_PATH", MODEL)
    tokenizer = AutoTokenizer.from_pretrained(source, revision=REVISION)
    model = AutoModelForSequenceClassification.from_pretrained(source, revision=REVISION)
    print(f"{MODEL} ({device})")
    return tokenizer, model.eval().to(device)


def _text(item):
    parts = [item.get("title") or item.get("quote"), item.get("result_requirements"), item.get("completed_work")]
    return " ".join(dict.fromkeys(part.strip() for part in parts if part))


def _score_pairs(pairs):
    import torch

    pending = list(dict.fromkeys(pair for pair in pairs if pair not in _scores))
    if not pending:
        return
    tokenizer, model = _load()
    with torch.inference_mode():
        for start in range(0, len(pending), BATCH_SIZE):
            batch = pending[start:start + BATCH_SIZE]
            inputs = tokenizer(batch, padding=True, truncation=True, max_length=512, return_tensors="pt")
            logits = model(**inputs.to(model.device)).logits.flatten()
            _scores.update(zip(batch, logits.float().sigmoid().tolist(), strict=True))


def similarity(left: dict, right: dict) -> float:
    pair = (_text(left), _text(right))
    if pair not in _scores:
        _score_pairs([pair])
    return _scores[pair]


def run(items: list[dict], limits: dict) -> list[dict]:
    return _run(items, limits, similarity, similarity)


def _run(items, limits, numbered_score, candidate_score):
    _scores.clear()
    rows = [item for item in items if _usable(item)]
    groups = defaultdict(list)
    for row in rows:
        number = _number(row.get("task_number"))
        if number:
            groups[number].append(row)

    numbered = []
    for group in groups.values():
        sources = [item for item in group if item["document_id"] != "report"]
        reports = [item for item in group if item["document_id"] == "report"]
        pairs = product(sources, reports) if reports else combinations(sources, 2)
        numbered.extend((a, b) for a, b in pairs if a["document_id"] != b["document_id"])

    used = {row["item_id"] for pair in numbered for row in pair}
    rest = [item for item in rows if item["item_id"] not in used]
    sources = [item for item in rest if item["document_id"] != "report"]
    reports = [item for item in rest if item["document_id"] == "report"]
    candidates = list(product(sources, reports))
    _score_pairs((_text(a), _text(b)) for a, b in numbered + candidates)

    links = []

    def add(relation, pair, score, note):
        links.append({
            "alignment_id": f"bge-{len(links) + 1}",
            "relation": relation,
            "item_ids": [item["item_id"] for item in pair],
            "score": round(score, 4),
            "note": note,
            "field_mismatches": _mismatches(*pair) if relation == "same_work" else [],
        })

    for left, right in numbered:
        score = numbered_score(left, right)
        if score >= limits["match_same_work_min_score"]:
            add("same_work", (left, right), score, "Совпадают номер и смысл работы")
        else:
            add("uncertain", (left, right), score, "Номер совпадает, нужна сверка описаний")

    # Для разных номеров оставляем только лучшую свободную пару
    ranked = [(candidate_score(a, b), a, b) for a, b in candidates]
    for score, left, right in sorted(ranked, key=lambda row: row[0], reverse=True):
        if score < limits["manual_review_below"]:
            break
        if left["item_id"] in used or right["item_id"] in used:
            continue
        add("uncertain", (left, right), score, "Похожие описания без общего номера")
        used.update((left["item_id"], right["item_id"]))

    for row in rest:
        if row["item_id"] not in used:
            relation = "extra_in_report" if row["document_id"] == "report" else "missing_in_report"
            add(relation, (row,), limits["rule_confidence"], "Не найдена подходящая пара")
    return links
