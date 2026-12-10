"""Общий прогон подходов: одни и те же пары и одна форма записи."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAIRS = ROOT / "sch" / "examples" / "match_pairs.json"
THRESHOLDS = ROOT / "sch" / "thresholds.json"
RUNS = ROOT / "tests" / "models" / "runs"


def load_pairs() -> list[dict]:
    """Прочитать пары из sch/examples/match_pairs.json."""
    return json.loads(PAIRS.read_text(encoding="utf-8"))


def load_limits() -> dict:
    """Прочитать пороги, с которыми рабочий match сравнивает score."""
    return json.loads(THRESHOLDS.read_text(encoding="utf-8"))


def flatten(cases: list[dict]) -> list[dict]:
    """Собрать из пар тот список WorkItem, который получает match."""
    items = []
    for case in cases:
        items.append(case["left"])
        if case.get("right") is not None:
            items.append(case["right"])
    return items


def judge(case: dict, alignments: list[dict], limits: dict, text_score: float | None) -> dict:
    """Сверить одну пару с ожидаемой связью из примера."""
    expect = case["expect_relation"]
    ids = {case["left"]["item_id"]}
    if case.get("right") is not None:
        ids.add(case["right"]["item_id"])
    covering = [item for item in alignments if ids <= set(item["item_ids"])]
    chosen = next((item for item in covering if item["relation"] == expect), None)
    if chosen is None and covering:
        chosen = covering[0]
    relation = chosen["relation"] if chosen else None
    score = chosen["score"] if chosen else None
    mismatches = list(chosen["field_mismatches"]) if chosen else []
    ok = relation == expect
    if ok and expect == "same_work":
        ok = score >= float(limits["match_same_work_min_score"]) and "title_mismatch" not in mismatches
    return {
        "case_id": case["case_id"],
        "expect_relation": expect,
        "relation": relation,
        "score": score,
        "text_score": None if text_score is None else round(text_score, 3),
        "field_mismatches": mismatches,
        "ok": ok,
    }


def execute(name: str, approach) -> Path:
    """Прогнать подход и записать один файл в tests/models/runs."""
    cases = load_pairs()
    limits = load_limits()
    alignments = approach.run(flatten(cases), limits)
    judged = []
    for case in cases:
        text_score = None
        if case.get("right") is not None:
            text_score = approach.similarity(case["left"], case["right"])
        judged.append(judge(case, alignments, limits, text_score))
    passed = sum(1 for item in judged if item["ok"])
    record = {
        "date": date.today().isoformat(),
        "approach": name,
        "model": getattr(approach, "MODEL", None),
        "command": f"uv run python -m experiments.match {name}",
        "passed": passed,
        "failed": len(judged) - passed,
        "cases": judged,
        "alignments": alignments,
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    path = RUNS / f"{record['date']}-{name}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in judged:
        mark = "ok" if item["ok"] else "fail"
        print(f"{mark}  {item['case_id']}: {item['relation']}  score={item['score']}")
    print(f"{passed}/{len(judged)}  {path.relative_to(ROOT)}")
    return path
