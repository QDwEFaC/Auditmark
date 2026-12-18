"""Локальное сопоставление текстов через BGE-reranker"""

from itertools import batched, product

from experiments.match.bge import BATCH_SIZE, score_batch
from experiments.morphism.plugins import still_listening

id = "bge"
name = "BGE-reranker"
order = 40


def links(left: list[dict], right: list[dict]) -> list[dict]:
    found = []
    for batch in batched(product(left, right), BATCH_SIZE):
        if not still_listening():
            break
        pairs = [(a["text"], b["text"]) for a, b in batch]
        try:
            scores = score_batch(pairs, local_only=True)
        except ImportError as exc:
            raise ValueError("Установите пакеты из experiments/match/bge/requirements.txt") from exc
        except OSError as exc:
            raise ValueError("Не удалось загрузить BGE. Проверьте путь к весам в BGE_MODEL_PATH") from exc
        for (a, b), score in zip(batch, scores, strict=True):
            found.append({"source": a["id"], "target": b["id"], "strength": score})
    return found
