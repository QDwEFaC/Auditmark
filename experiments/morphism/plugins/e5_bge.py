"""Плагин Morpheus: E5 как основной сигнал, BGE для спорных пар."""

from __future__ import annotations

from functools import lru_cache

id = "e5_bge"
name = "E5 to BGE"
order = 30

E5_MODEL = "intfloat/multilingual-e5-small"
BGE_MODEL = "BAAI/bge-reranker-v2-m3"
BGE_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"

E5_SAME_WORK_MIN = 0.89


def _text(item: dict) -> str:
    parts = [
        item.get("title"),
        item.get("body"),
        item.get("text"),
    ]

    return " ".join(
        dict.fromkeys(
            str(part).strip()
            for part in parts
            if part and str(part).strip()
        )
    )


@lru_cache(maxsize=1)
def _e5():
    import torch
    from sentence_transformers import SentenceTransformer

    device = "cuda" if torch.cuda.is_available() else "cpu"

    return SentenceTransformer(
        E5_MODEL,
        device=device,
        model_kwargs={
            "low_cpu_mem_usage": False,
        },
    )

@lru_cache(maxsize=1)
def _bge():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"

    tokenizer = AutoTokenizer.from_pretrained(
        BGE_MODEL,
        revision=BGE_REVISION,
    )

    model = AutoModelForSequenceClassification.from_pretrained(
        BGE_MODEL,
        revision=BGE_REVISION,
        low_cpu_mem_usage=False,
    ).eval().to(device)

    return tokenizer, model, device

def _e5_score(left_text: str, right_text: str) -> float:

    import torch

    model = _e5()

    vectors = model.encode(
        [
            f"query: {left_text}",
            f"query: {right_text}",
        ],
        normalize_embeddings=True,
        convert_to_tensor=True,
        show_progress_bar=False,
    )

    return float(torch.dot(vectors[0], vectors[1]).item())


def _bge_score(left_text: str, right_text: str) -> float:
    import torch
    tokenizer, model, device = _bge()

    encoded = tokenizer(
        [left_text],
        [right_text],
        padding=True,
        truncation=True,
        max_length=512,
        return_tensors="pt",
    ).to(device)

    with torch.inference_mode():
        logit = float(
            model(**encoded).logits.flatten()[0].item()
        )

    return float(torch.sigmoid(torch.tensor(logit)).item())


def links(left: list[dict], right: list[dict]) -> list[dict]:
    found = []

    for source in left:
        source_text = _text(source)

        if not source_text:
            continue

        for target in right:
            target_text = _text(target)

            if not target_text:
                continue

            e5_strength = _e5_score(
                source_text,
                target_text,
            )

            if e5_strength >= E5_SAME_WORK_MIN:
                strength = e5_strength
            else:
                strength = _bge_score(
                    source_text,
                    target_text,
                )

            if strength <= 0:
                continue

            found.append(
                {
                    "source": source["id"],
                    "target": target["id"],
                    "strength": round(
                        min(1.0, float(strength)),
                        3,
                    ),
                }
            )

    return found
