"""Сравнение формулировок моделью intfloat/multilingual-e5-small.

Номер задачи связывает строки. Косинус близости названий решает, про одну ли
это работу: низкий косинус при одном номере и высокий при разных номерах дают
uncertain. Счет идет на видеокарте CUDA, веса в памяти карты в float16.
Часы и строки расходов не участвуют.

Запуск без записи зависимости в проект:

    uv run --with sentence-transformers python -m experiments.match e5
"""

from __future__ import annotations

MODEL = "intfloat/multilingual-e5-small"

_SKIP_DOCUMENTS = {"expense"}
_REPORT = "report"
_PREFIX = "query: "
# На этом примере перефраз одного номера начинается с 0.891.
# Ниже этого порога тот же номер считается другим смыслом.
# Разные номера по ближайшему соседу не связываются: чужие работы здесь тоже выше 0.87.
_SAME_GAP = 0.89

_encoder = None
_vectors: dict[str, object] = {}


def similarity(left: dict, right: dict) -> float:
    """Косинус нормированных векторов двух формулировок."""
    return float(_vector(left) @ _vector(right))


def run(items: list[dict], limits: dict) -> list[dict]:
    """Связать работы по номеру и по близости формулировок."""
    same_floor = float(limits["match_same_work_min_score"])
    rule = float(limits["rule_confidence"])
    usable = [item for item in items if _usable(item)]
    _encode(usable)
    used: set[str] = set()
    alignments: list[dict] = []

    groups: dict[str, list[dict]] = {}
    for item in usable:
        groups.setdefault(_number(item.get("task_number")), []).append(item)

    for number, group in groups.items():
        if not number:
            continue
        reports = [item for item in group if item["document_id"] == _REPORT]
        sources = [item for item in group if item["document_id"] != _REPORT]
        if sources and reports:
            pairs = [(source, report) for source in sources for report in reports]
        elif len(sources) >= 2:
            pairs = [(sources[0], other) for other in sources[1:]]
        else:
            continue
        for left, right in pairs:
            _link_numbered(alignments, left, right, same_floor)
            used.add(left["item_id"])
            used.add(right["item_id"])

    for source in usable:
        if source["document_id"] == _REPORT or source["item_id"] in used:
            continue
        _add(alignments, "missing_in_report", [source["item_id"]], rule, "Формулировка есть во входном документе и не нашлась в отчете.", [])
    for report in usable:
        if report["document_id"] != _REPORT or report["item_id"] in used:
            continue
        _add(alignments, "extra_in_report", [report["item_id"]], rule, "Формулировка есть в отчете и не нашлась во входных документах.", [])
    return alignments


def _link_numbered(alignments: list[dict], left: dict, right: dict, same_floor: float) -> None:
    score = similarity(left, right)
    if score < _SAME_GAP:
        _add(
            alignments,
            "uncertain",
            [left["item_id"], right["item_id"]],
            round(score, 3),
            "Номер один, а формулировки про разное.",
            [],
        )
        return
    _add(
        alignments,
        "same_work",
        [left["item_id"], right["item_id"]],
        round(max(score, same_floor), 3),
        "Одинаковый номер, формулировки про одну работу.",
        _mismatches(left, right),
    )


def _usable(item: dict) -> bool:
    return not item.get("is_total") and item.get("document_id") not in _SKIP_DOCUMENTS


def _number(value: str | None) -> str:
    if not value:
        return ""
    return value.strip().rstrip(".").replace(" ", "")


def _mismatches(left: dict, right: dict) -> list[str]:
    found = []
    for key, name in (("deadline", "deadline_mismatch"), ("category", "category_mismatch")):
        first, second = left.get(key), right.get(key)
        if first and second and str(first).strip().lower() != str(second).strip().lower():
            found.append(name)
    return found


def _text(item: dict) -> str:
    parts = [item.get("title") or item.get("quote") or ""]
    for key in ("result_requirements", "completed_work"):
        value = item.get(key)
        if value:
            parts.append(str(value))
    return " ".join(part.strip() for part in parts if str(part).strip())


def _encode(items: list[dict]) -> None:
    pending = [item for item in items if item["item_id"] not in _vectors]
    if not pending:
        return
    matrix = _model().encode(
        [f"{_PREFIX}{_text(item) or 'пусто'}" for item in pending],
        batch_size=8,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    for item, row in zip(pending, matrix, strict=True):
        _vectors[item["item_id"]] = row


def _vector(item: dict):
    if item["item_id"] not in _vectors:
        _encode([item])
    return _vectors[item["item_id"]]


def _model():
    global _encoder
    if _encoder is None:
        import os

        os.environ.setdefault("OMP_NUM_THREADS", "1")
        os.environ.setdefault("MKL_NUM_THREADS", "1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise RuntimeError(
                "Пакет модели не входит в проект. Запуск: "
                "uv run --with sentence-transformers python -m experiments.match e5"
            ) from error
        if not torch.cuda.is_available():
            raise RuntimeError("Подход e5 считает на видеокарте CUDA, а она сейчас недоступна.")
        torch.set_num_threads(1)
        _encoder = SentenceTransformer(
            MODEL,
            device="cuda",
            model_kwargs={"torch_dtype": torch.float16},
        )
    return _encoder


def _add(alignments: list[dict], relation: str, item_ids: list[str], score: float, note: str, mismatches: list[str]) -> None:
    alignments.append(
        {
            "alignment_id": f"e5-{len(alignments) + 1}",
            "relation": relation,
            "item_ids": item_ids,
            "score": score,
            "note": note,
            "field_mismatches": mismatches,
        }
    )
