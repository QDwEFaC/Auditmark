"""Сопоставление работ по номеру и оценке пары текстов BGE"""

import os
import re
from collections import Counter, defaultdict
from functools import cache
from itertools import combinations, product

from ..texts import _STOP, _mismatches, _number, _stem, _usable

MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
BATCH_SIZE = 16
_scores = {}

_NOT_DONE = re.compile(
    r"\b(?:не\s+(?:выполнен|проведен|оказан|предоставлен|подготовлен|разработан|передан|состоял)"
    r"\w*|отменен\w*|вместо|перенесен\w*|запланирован\w*|планируется)\b"
)


@cache
def _load(local_only=False):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    if torch.cuda.is_available():
        device = "cuda"
    elif torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"
    source = os.environ.get("BGE_MODEL_PATH", MODEL)
    options = dict(revision=REVISION, local_files_only=local_only)
    tokenizer = AutoTokenizer.from_pretrained(source, **options)
    model = AutoModelForSequenceClassification.from_pretrained(source, **options)
    print(f"{MODEL} ({device})")
    return tokenizer, model.eval().to(device)


def _text(item):
    parts = [item.get("title") or item.get("quote"), item.get("result_requirements"), item.get("completed_work")]
    return " ".join(dict.fromkeys(part.strip() for part in parts if part))


def score_batch(batch, *, local_only=False):
    import torch

    tokenizer, model = _load(local_only)
    with torch.inference_mode():
        inputs = tokenizer(batch, padding=True, truncation=True, max_length=512, return_tensors="pt")
        logits = model(**inputs.to(model.device)).logits.flatten()
        return logits.float().sigmoid().tolist()


def _score_pairs(pairs):
    pending = list(dict.fromkeys(pair for pair in pairs if pair not in _scores))
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start:start + BATCH_SIZE]
        _scores.update(zip(batch, score_batch(batch), strict=True))


def similarity(left: dict, right: dict) -> float:
    pair = (_text(left), _text(right))
    if pair not in _scores:
        _score_pairs([pair])
    return _scores[pair]


def _numbered(left, right):
    result = (right.get("completed_work") or right.get("quote") or "").lower().replace("ё", "е")
    if right["document_id"] == "report":
        if _NOT_DONE.search(result):
            return 0.0
        # У коротких формулировок модель может недооценить смену формы глагола
        words = re.findall(r"[а-яa-z]{4,}", (left.get("title") or "").lower().replace("ё", "е"))
        if len(words) >= 2 and "не" not in result.split() and all(
            re.search(r"\b" + word[:5], result) for word in words
        ):
            return max(0.8, similarity(left, right))
    # Номер и смысл дают общую оценку связи, исходный балл BGE остается в text_score
    return (2 + similarity(left, right)) / 3


def _terms(item):
    title = (item.get("title") or item.get("quote") or "").lower().replace("ё", "е")
    return {_stem(word) for word in re.findall(r"[а-яa-z]{3,}", title) if word not in _STOP}


def run(items: list[dict], limits: dict) -> list[dict]:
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

    terms = {row["item_id"]: _terms(row) for row in rows}
    counts = Counter(word for words in terms.values() for word in words)

    def candidate(left, right):
        # Редкое общее слово дает повод проверить пару, но не подтверждает выполнение
        shared = terms[left["item_id"]] & terms[right["item_id"]]
        overlap = sum(2 / counts[word] for word in shared)
        first = (left.get("title") or "").lower().split()
        second = (right.get("title") or "").lower().split()
        if first and second and first[0] == second[0] and len(first[0]) >= 3:
            overlap += 0.5
        score = similarity(left, right)
        return max(score, min(1.0, overlap) * 0.9 + score * 0.1)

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
        score = _numbered(left, right)
        if score >= limits["match_same_work_min_score"]:
            add("same_work", (left, right), score, "Совпадают номер и смысл работы")
        else:
            add("uncertain", (left, right), score, "Номер совпадает, нужна сверка описаний")

    # Для разных номеров оставляем только лучшую свободную пару
    ranked = [(candidate(a, b), a, b) for a, b in candidates]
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
