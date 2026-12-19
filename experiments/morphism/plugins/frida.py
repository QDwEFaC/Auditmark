"""Сопоставление текстов через FRIDA (ai-forever/FRIDA)."""

from experiments.morphism.plugins import still_listening
import threading

id = "frida"
name = "FRIDA"
order = 50

_MODEL = "ai-forever/FRIDA"
_PREFIX = "paraphrase: "
_encoder = None
_cache: dict[str, object] = {}
_load_lock = threading.Lock()


def _model():
    global _encoder
    if _encoder is None:
        with _load_lock:
            if _encoder is None:  # double-checked locking
                import os
                os.environ.setdefault("OMP_NUM_THREADS", "1")
                os.environ.setdefault("MKL_NUM_THREADS", "1")
                os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
                try:
                    from sentence_transformers import SentenceTransformer
                except ImportError as exc:
                    raise ValueError(
                        "FRIDA не установлена. Запуск: uv run --with sentence-transformers ..."
                    ) from exc
                _encoder = SentenceTransformer(
                    _MODEL,
                    device="cpu",
                    local_files_only=True,
                    model_kwargs={"low_cpu_mem_usage": False},
                )
    return _encoder


def _vector(text: str):
    if text not in _cache:
        _cache[text] = _model().encode(
            f"{_PREFIX}{text}", normalize_embeddings=True, show_progress_bar=False
        )
    return _cache[text]


def _similarity(left: str, right: str) -> float:
    return float(_vector(left) @ _vector(right))


def links(left: list[dict], right: list[dict]) -> list[dict]:
    print(f"FRIDA: left={len(left)}, right={len(right)}")
    found = []
    for a in left:
        if not still_listening():
            break
        for b in right:
            score = _similarity(a["text"], b["text"])
            if score > 0:
                found.append({"source": a["id"], "target": b["id"], "strength": score})
    print(f"FRIDA: found={len(found)}")
    return found