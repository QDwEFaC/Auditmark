"""Арифметические проверки строк работ и связей same_work"""

import json
from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from contracts import Alignment, CalcContext, Finding, FindingType, Package, Relation, WorkItem

from .common import _finding, _number, _text
from .context import check_context

THRESHOLDS = Path(__file__).resolve().parents[2] / "sch" / "thresholds.json"


def _check_row(item: WorkItem, tolerance: Decimal, confidence: float) -> list[Finding]:
    hours, rate, cost = (item[key] for key in ("labor_hours", "hourly_rate", "cost"))
    if not item["is_total"] and hours is not None and rate is not None and cost is not None:
        expected = _number(hours) * _number(rate)
        if abs(expected - _number(cost)) > tolerance:
            return [_finding(
                FindingType.COST_NOT_HOURS_TIMES_RATE, [item], confidence,
                f"Стоимость по часам и ставке: {_text(expected)} руб., указано {cost} руб.",
                "Сверить стоимость с произведением часов на ставку.",
                _text(expected), _text(_number(cost)),
            )]

    negative = any(value is not None and value < 0 for value in (hours, rate, cost))
    zero_rate = rate == 0 and cost is not None and cost != 0
    if negative or zero_rate:
        return [_finding(
            FindingType.NUMERIC_ANOMALY, [item], confidence,
            "Отрицательное числовое значение." if negative else "Нулевая ставка при ненулевой стоимости.",
            "Проверить часы, ставку и стоимость в исходной строке.",
        )]
    return []


def _check_document(items: list[WorkItem], tolerance: Decimal, confidence: float) -> list[Finding]:
    findings = []
    rows = [item for item in items if not item["is_total"]]
    by_number = defaultdict(list)
    for item in rows:
        if item["task_number"]:
            by_number[item["task_number"]].append(item)
    for number, duplicates in by_number.items():
        if len(duplicates) > 1:
            findings.append(_finding(
                FindingType.DUPLICATE_ITEM, duplicates, confidence,
                f"Номер задачи {number} повторяется {len(duplicates)} раз в документе.",
                "Проверить повторные позиции.",
            ))

    # Итоги разных таблиц и вложений нельзя сверять со всеми строками документа
    totals = [item for item in items if item["is_total"]]
    if len(totals) != 1 or totals[0]["cost"] is None:
        return findings
    if not rows or any(item["cost"] is None for item in rows):
        return findings
    total = totals[0]
    expected = sum((_number(item["cost"]) for item in rows), Decimal(0))
    actual = _number(total["cost"])
    if abs(expected - actual) > tolerance:
        findings.append(_finding(
            FindingType.TOTAL_MISMATCH, [total, *rows], confidence,
            f"Сумма позиций: {_text(expected)} руб., указанный итог: {_text(actual)} руб.",
            "Пересчитать итог по строкам документа.",
            _text(expected), _text(actual),
        ))
    return findings


def _check_labor(work_items: list[WorkItem], alignments: list[Alignment], confidence: float) -> list[Finding]:
    findings = []
    by_id = {item["item_id"]: item for item in work_items}
    seen = set()
    for alignment in alignments:
        if alignment["relation"] != Relation.SAME_WORK:
            continue
        items = [by_id[item_id] for item_id in alignment["item_ids"] if item_id in by_id]
        for left, right in combinations(items, 2):
            pair = tuple(sorted((left["item_id"], right["item_id"])))
            if pair in seen or left["document_id"] == right["document_id"]:
                continue
            seen.add(pair)
            if left["is_total"] or right["is_total"]:
                continue
            hours_left, hours_right = left["labor_hours"], right["labor_hours"]
            if hours_left is None or hours_right is None or hours_left == hours_right:
                continue
            findings.append(_finding(
                FindingType.LABOR_MISMATCH, [left, right], confidence,
                f"У связанной работы указано разное число часов: {hours_left} и {hours_right}.",
                "Сверить трудоемкость связанной работы в двух документах.",
                _text(_number(hours_left)), _text(_number(hours_right)),
            ))
    return findings


def check(
    work_items: list[WorkItem], alignments: list[Alignment],
    package: Package | None = None, context: CalcContext | None = None,
) -> list[Finding]:
    thresholds = json.loads(THRESHOLDS.read_text(encoding="utf-8"))
    tolerance = _number(thresholds["money_abs_tolerance"])
    confidence = thresholds["rule_confidence"]
    findings = []
    documents = defaultdict(list)
    for item in work_items:
        documents[item["document_id"]].append(item)
        findings.extend(_check_row(item, tolerance, confidence))
    for items in documents.values():
        findings.extend(_check_document(items, tolerance, confidence))
    findings.extend(_check_labor(work_items, alignments, confidence))
    if context is not None:
        if package is None:
            raise ValueError("Для calc_context нужен пакет документов")
        findings.extend(check_context(work_items, package, context, tolerance, confidence))
    total_evidence = [
        {"document_id": item["document_id"], "page": item["page"], "quote": item["quote"]}
        for item in work_items if item["is_total"]
    ]
    covered_totals = [
        evidence for finding in findings if finding["type"] == FindingType.TOTAL_MISMATCH
        for evidence in finding["evidence"] if evidence in total_evidence
    ]
    # Ошибка итога заменяет его аномалию, но не аномалии строк, вошедших в сумму
    findings = [
        finding for finding in findings
        if finding["type"] != FindingType.NUMERIC_ANOMALY
        or finding["evidence"][0] not in covered_totals
    ]
    for index, finding in enumerate(findings, start=1):
        finding["finding_id"] = f"calc-{index}"
    return findings
