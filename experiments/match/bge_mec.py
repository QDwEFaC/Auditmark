"""BGE с учетом номера работы, общих слов и явного отказа от выполнения"""

import re
from collections import Counter

from . import bge, texts

MODEL = bge.MODEL
similarity = bge.similarity

_NOT_DONE = re.compile(
    r"\b(?:не\s+(?:выполнен|проведен|оказан|предоставлен|подготовлен|разработан|передан|состоял)"
    r"\w*|отменен\w*|вместо|перенесен\w*|запланирован\w*|планируется)\b"
)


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
    return {texts._stem(word) for word in re.findall(r"[а-яa-z]{3,}", title) if word not in texts._STOP}


def run(items: list[dict], limits: dict) -> list[dict]:
    rows = [row for row in items if texts._usable(row)]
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

    return bge._run(items, limits, _numbered, candidate)
