"""
Калибровка эмбеддинг-модели для сопоставления работ (модуль match).

Скрипт берёт новую модель с Hugging Face и подбирает для неё параметры
floor и ceiling, чтобы её оценки схожести совпали по шкале с эталонной
моделью из sch/embeddings.json. Подбор идёт по медианам косинусной близости
названий для групп «одна и та же работа» и «похожая, но другая работа».

Затем скрипт прогоняет сопоставление на всём эталонном наборе, считает,
сколько случаев пройдено, и печатает готовую запись для реестра моделей
и запас относительно порогов для названий и для пары «постановка/результат».

Запуск:
    python -m experiments.match.calibrate <модель> [--prefix ТЕКСТ] [--reference МОДЕЛЬ]
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import match as matcher
from experiments.match.common import flatten, judge, load_limits, load_pairs

REPORT = matcher.DocumentRole.REPORT


def title(item: dict) -> str:
    return item["title"] or item["quote"] or ""


def brief(item: dict, field: str) -> str:
    text = title(item)
    return matcher._brief({"text": text, "item": item}, field) if item[field] else ""


def benchmark() -> list[dict]:
    rows = []
    for case in load_pairs():
        left, right = case["left"], case.get("right")
        if right is None:
            continue
        planning, report = (right, left) if matcher._role(left) == REPORT else (left, right)
        gap = case["case_id"].startswith("uncertain-gap")
        rows.append(
            {
                "case_id": case["case_id"],
                "group": "pos" if case["expect_relation"] == "same_work" else ("gap" if gap else "lex"),
                "title": [title(left), title(right)],
                "body": [brief(planning, "result_requirements"), brief(report, "completed_work")],
            }
        )
    return rows


def cosines(name: str, rows: list[dict], prefix: str) -> dict:
    texts = sorted({text for row in rows for text in row["title"] + row["body"] if text})
    vectors = dict(
        zip(
            texts,
            matcher._embedding_model(name).encode(
                [prefix + text for text in texts],
                normalize_embeddings=True,
                convert_to_numpy=True,
            ),
        )
    )

    def cosine(pair: list[str]) -> float | None:
        first, second = pair
        return float(vectors[first] @ vectors[second]) if first and second else None

    return {
        "title": {row["case_id"]: cosine(row["title"]) for row in rows},
        "body": {row["case_id"]: cosine(row["body"]) for row in rows},
    }


def group(scores: dict, rows: list[dict], kind: str, name: str) -> list[float]:
    return [
        scores[kind][row["case_id"]]
        for row in rows
        if row["group"] == name and scores[kind].get(row["case_id"]) is not None
    ]


def middle(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def scale(reference: dict, candidate: dict, rows: list[dict], base: dict) -> dict:
    def point(cosine: float) -> float:
        return (cosine - base["floor"]) / (base["ceiling"] - base["floor"])

    same = middle(group(candidate, rows, "title", "pos"))
    alike = middle(group(candidate, rows, "title", "lex"))
    if same <= alike:
        raise ValueError("Модель не разводит одну работу и похожую другую работу на эталоне")
    span = point(middle(group(reference, rows, "title", "pos"))) - point(
        middle(group(reference, rows, "title", "lex"))
    )
    slope = span / (same - alike)
    floor = same - point(middle(group(reference, rows, "title", "pos"))) / slope
    return {"floor": round(floor, 3), "ceiling": round(floor + 1 / slope, 3)}


def settled(name: str, entry: dict) -> tuple[int, int]:
    cases = load_pairs()
    limits = load_limits()
    saved = {flag: os.environ.get(flag) for flag in (matcher.EMBEDDINGS_FLAG, matcher.EMBEDDING_MODEL_FLAG)}
    original = matcher.MODELS
    with tempfile.TemporaryDirectory() as folder:
        registry = Path(folder) / "embeddings.json"
        registry.write_text(json.dumps({"default": name, "models": {name: entry}}), encoding="utf-8")
        matcher.MODELS = registry
        os.environ[matcher.EMBEDDINGS_FLAG] = "1"
        os.environ.pop(matcher.EMBEDDING_MODEL_FLAG, None)
        try:
            alignments = matcher.match(flatten(cases))
        finally:
            matcher.MODELS = original
            for flag, value in saved.items():
                if value is None:
                    os.environ.pop(flag, None)
                else:
                    os.environ[flag] = value
    return sum(judge(case, alignments, limits, None)["ok"] for case in cases), len(cases)


def report(name: str, prefix: str, entry: dict, scores: dict, rows: list[dict], passed: int, total: int) -> None:
    span = entry["ceiling"] - entry["floor"]
    same_min = float(load_limits()["match_same_work_min_score"])
    gap_max = matcher.GAP_MAX_SCORE

    def score(cosine: float) -> float:
        return min(max((cosine - entry["floor"]) / span, 0.0), 1.0)

    print(f"Модель {name}, префикс «{prefix}»")
    print("Запись для sch/embeddings.json:")
    print(f'    "{name}": {json.dumps(entry, ensure_ascii=False)}')
    print(
        f"Названия, порог {same_min:.2f}: одна работа не ниже {score(min(group(scores, rows, 'title', 'pos'))):.3f}, "
        f"похожая другая работа не выше {score(max(group(scores, rows, 'title', 'lex'))):.3f}, "
        f"другая работа под тем же номером не выше {score(max(group(scores, rows, 'title', 'gap'))):.3f}"
    )
    print(
        f"Постановка и результат, порог {gap_max:.2f}: "
        f"одна работа не ниже {score(min(group(scores, rows, 'body', 'pos'))):.3f}, "
        f"другая работа не выше {score(max(group(scores, rows, 'body', 'gap'))):.3f}"
    )
    print(f"Эталон: {passed} из {total}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m experiments.match.calibrate")
    parser.add_argument("model", help="имя модели на Hugging Face")
    parser.add_argument("--prefix", default="", help="текст, который ставится перед каждым названием")
    parser.add_argument("--reference", help="модель из sch/embeddings.json, чья шкала берется за образец")
    arguments = parser.parse_args()

    registry = json.loads(matcher.MODELS.read_text(encoding="utf-8"))
    settings = registry["models"][arguments.reference or registry["default"]]
    rows = benchmark()
    reference = cosines(arguments.reference or registry["default"], rows, settings.get("prefix", ""))
    candidate = cosines(arguments.model, rows, arguments.prefix)
    base = {"floor": float(settings["floor"]), "ceiling": float(settings["ceiling"])}
    entry = scale(reference, candidate, rows, base)
    if arguments.prefix:
        entry = {"prefix": arguments.prefix, **entry}
    passed, total = settled(arguments.model, entry)
    report(arguments.model, arguments.prefix, entry, candidate, rows, passed, total)


if __name__ == "__main__":
    main()
