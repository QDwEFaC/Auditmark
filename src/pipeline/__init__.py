"""Сборка слоев. Единственное место, которому можно вызывать остальные модули.

Пункт ТЗ: "Миссия", требования воспроизводимого запуска и "Ограничение по развертыванию".
Локальный прогон без обязательной отправки документов наружу. Смысл проверок задают соседние модули.
Владелец: тимлид.

Команда из корня проекта прогоняет комплект, а не диагностику заглушек:
PYTHONPATH=src uv run python -m pipeline
Без аргументов берется sch/examples/package, отчет пишется в каталог out.
Свои пути: python -m pipeline каталог_комплекта каталог_отчета.
Файл calc_context.json рядом с манифестом передается в расчет.
Если файла нет, контекст собирается из ролей: строки работ одной калькуляции и одна пара итогов с одним расходом.
run_examples остается проверкой готовых JSON и в отчет ничего не пишет.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from calc import check
from contracts import (
    Alignment,
    CalcContext,
    FieldMismatch,
    Finding,
    FindingType,
    Relation,
    RunResult,
    Severity,
    WorkItem,
)
from eval import compare
from extract import extract
from ingest import ingest
from match import match
from report import write_csv, write_html, write_json
from vision import check_images

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "sch" / "examples"


def _call(name: str, fn, *args):
    try:
        return fn(*args), "ok"
    except NotImplementedError:
        return None, "stub"


def run_examples() -> dict:
    hours = json.loads((EXAMPLES / "hours_rate_items.json").read_text(encoding="utf-8"))
    total = json.loads((EXAMPLES / "total_items.json").read_text(encoding="utf-8"))
    expected_hours = json.loads(
        (EXAMPLES / "hours_rate_findings.json").read_text(encoding="utf-8")
    )
    findings, calc_state = _call("calc", check, hours + total, [])
    summary = None
    eval_state = "skipped"
    if findings is not None:
        summary, eval_state = _call("eval", compare, expected_hours, findings)
    return {
        "extract": _call("extract", extract, {"package_id": "brief", "documents": []})[1],
        "match": _call("match", match, hours)[1],
        "calc": calc_state,
        "vision": _call("vision", check_images, {"package_id": "brief", "documents": []})[1],
        "eval": eval_state,
        "eval_summary": summary,
    }


def _evidence(items: list[WorkItem]) -> list[dict[str, str | int]]:
    return [
        {"document_id": item["document_id"], "page": item["page"], "quote": item["quote"]}
        for item in items
    ]


def _finding(
    finding_id: str,
    kind: FindingType,
    severity: Severity,
    score: float,
    summary: str,
    manual: bool,
    items: list[WorkItem],
) -> Finding:
    return {
        "finding_id": finding_id,
        "type": kind,
        "severity": severity,
        "confidence": score,
        "summary": summary,
        "manual_review": manual,
        "recommendation": None,
        "expected": None,
        "actual": None,
        "evidence": _evidence(items),
    }


def findings_from_alignments(
    work_items: list[WorkItem], alignments: list[Alignment]
) -> list[Finding]:
    """Переводит Alignment в Finding типов ALIGNMENT_FINDING_TYPES.

    same_work сам по себе ошибкой не является. Ошибками становятся только
    field_mismatches этой пары и relation missing_in_report, extra_in_report, uncertain.
    """
    by_id = {item["item_id"]: item for item in work_items}
    findings: list[Finding] = []
    limits = json.loads((ROOT / "sch" / "thresholds.json").read_text(encoding="utf-8"))
    same_min = float(limits["match_same_work_min_score"])
    review_below = float(limits["manual_review_below"])
    field_severity = {
        FieldMismatch.ID: Severity.HIGH,
        FieldMismatch.TITLE: Severity.HIGH,
        FieldMismatch.DEADLINE: Severity.MEDIUM,
        FieldMismatch.CATEGORY: Severity.MEDIUM,
    }
    for index, alignment in enumerate(alignments, start=1):
        items = [by_id[item_id] for item_id in alignment["item_ids"] if item_id in by_id]
        if not items:
            continue
        score = float(alignment["score"])
        summary = alignment["note"] or items[0]["title"] or items[0]["quote"]
        if alignment["relation"] == Relation.SAME_WORK:
            for mismatch in alignment["field_mismatches"]:
                mismatch_name = mismatch.value if isinstance(mismatch, FieldMismatch) else mismatch
                mismatch_kind = FieldMismatch(mismatch_name)
                findings.append(
                    _finding(
                        f"align-{index}-{mismatch_name}",
                        FindingType(mismatch_name),
                        Severity.LOW if score < review_below else field_severity[mismatch_kind],
                        score,
                        summary,
                        score < same_min,
                        items,
                    )
                )
            continue
        kind = {
            Relation.MISSING_IN_REPORT: FindingType.MISSING_IN_REPORT,
            Relation.EXTRA_IN_REPORT: FindingType.EXTRA_IN_REPORT,
            Relation.UNCERTAIN: FindingType.SEMANTIC_MISMATCH,
        }.get(alignment["relation"])
        if kind is None:
            continue
        uncertain = alignment["relation"] == Relation.UNCERTAIN
        findings.append(
            _finding(
                f"align-{index}",
                kind,
                Severity.LOW if uncertain or score < review_below else Severity.HIGH,
                score,
                summary,
                uncertain or score < same_min,
                items,
            )
        )
    return findings


def _named(item: WorkItem) -> bool:
    return bool(re.findall(r"\w+", item["title"] or ""))


def _context_from_package(package: dict, work_items: list[WorkItem]) -> CalcContext | None:
    """Собирает контекст расходов из ролей, когда человек его не передал.

    Нужны ровно одна калькуляция и ровно один расход. В разрешенные строки входят
    только работы калькуляции с названием. Пара итогов ставится, когда у каждого
    из этих двух документов итог ровно один и у обоих есть стоимость.
    """
    def role_of(document: dict) -> str:
        role = document["role"]
        return getattr(role, "value", role)

    calculations = [doc for doc in package["documents"] if role_of(doc) == "calculation"]
    expenses = [doc for doc in package["documents"] if role_of(doc) == "expense"]
    if len(calculations) != 1 or len(expenses) != 1:
        return None
    calculation_id = calculations[0]["document_id"]
    expense_id = expenses[0]["document_id"]
    approved = [
        item["item_id"]
        for item in work_items
        if item["document_id"] == calculation_id and not item["is_total"] and _named(item)
    ]
    def totals(document_id: str) -> list[WorkItem]:
        return [
            item for item in work_items
            if item["document_id"] == document_id and item["is_total"]
        ]

    pairs = []
    calc_totals = totals(calculation_id)
    expense_totals = totals(expense_id)
    if (
        len(calc_totals) == 1
        and len(expense_totals) == 1
        and calc_totals[0]["cost"] is not None
        and expense_totals[0]["cost"] is not None
    ):
        pairs.append({
            "expected_item_id": calc_totals[0]["item_id"],
            "actual_item_id": expense_totals[0]["item_id"],
        })
    if not approved and not pairs:
        return None
    return {
        "expense_scopes": (
            [{"expense_document_id": expense_id, "calculation_item_ids": approved}]
            if approved else []
        ),
        "expense_proofs": [],
        "total_pairs": pairs,
    }


def run(
    source_dir: Path, out_dir: Path | None = None,
    calc_context: CalcContext | None = None,
) -> RunResult:
    """Прогоняет комплект через все слои и, если задан каталог, пишет отчет."""
    package = ingest(Path(source_dir))
    work_items = extract(package)
    alignments = match(work_items)
    if calc_context is None:
        calc_context = _calc_context(source_dir)
    if calc_context is None:
        calc_context = _context_from_package(package, work_items)
    findings = list(check(work_items, alignments, package=package, context=calc_context))
    findings.extend(findings_from_alignments(work_items, alignments))
    findings.extend(check_images(package))
    if out_dir is not None:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "findings.json"
        write_json(findings, json_path)
        write_csv(findings, out_dir / "findings.csv")
        write_html(json_path, out_dir / "findings.html")
    return {
        "package": package,
        "work_items": work_items,
        "alignments": alignments,
        "findings": findings,
    }


def _calc_context(source_dir: Path) -> CalcContext | None:
    path = Path(source_dir) / "calc_context.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _print_run(result: RunResult, out_dir: Path) -> None:
    findings = result["findings"]
    lines = [
        f"Комплект: {result['package']['package_id']}",
        f"Документов: {len(result['package']['documents'])}",
        f"Работ: {len(result['work_items'])}",
        f"Связей: {len(result['alignments'])}",
        f"Замечаний: {len(findings)}",
        f"Отчет: {Path(out_dir) / 'findings.html'}",
        "",
    ]
    for finding in findings:
        line = f"{finding['type']}\t{finding['severity']}\t{finding['summary']}"
        if finding["expected"] is not None or finding["actual"] is not None:
            line += f"\t{finding['expected']} -> {finding['actual']}"
        lines.append(line)
    print("\n".join(lines))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Прогон одного комплекта Auditmark.")
    parser.add_argument("source_dir", nargs="?", type=Path, default=EXAMPLES / "package")
    parser.add_argument("out_dir", nargs="?", type=Path, default=ROOT / "out")
    args = parser.parse_args(argv)
    result = run(args.source_dir, args.out_dir, calc_context=_calc_context(args.source_dir))
    _print_run(result, args.out_dir)


if __name__ == "__main__":
    main()
