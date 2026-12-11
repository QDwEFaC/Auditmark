"""Проверки расходов и сопоставимых итогов по заданным связям"""

import re
from decimal import Decimal
from pathlib import Path

from contracts import CalcContext, DocumentRole, Finding, FindingType, Package, WorkItem

from .common import _finding, _number, _text


def _name(value: str | None) -> str:
    return " ".join(re.findall(r"\w+", (value or "").casefold().replace("ё", "е")))


def check_context(
    work_items: list[WorkItem], package: Package, context: CalcContext,
    tolerance: Decimal, confidence: float,
) -> list[Finding]:
    by_id = {item["item_id"]: item for item in work_items}
    documents = {doc["document_id"]: doc for doc in package["documents"]}
    findings = []

    def item_by_id(item_id):
        if item_id not in by_id:
            raise ValueError(f"Не найдена строка calc_context: {item_id}")
        return by_id[item_id]

    def document_by_id(document_id):
        if document_id not in documents:
            raise ValueError(f"Не найден документ calc_context: {document_id}")
        return documents[document_id]

    def expense_by_id(item_id):
        item = item_by_id(item_id)
        doc = document_by_id(item["document_id"])
        if item["is_total"] or doc["role"] != DocumentRole.EXPENSE:
            raise ValueError(f"Ожидалась строка расхода: {item_id}")
        return item

    for scope in context["expense_scopes"]:
        doc = document_by_id(scope["expense_document_id"])
        if doc["role"] != DocumentRole.EXPENSE:
            raise ValueError("Для расходов нужен документ с ролью expense")
        approved = [item_by_id(item_id) for item_id in scope["calculation_item_ids"]]
        for item in approved:
            source = document_by_id(item["document_id"])
            if item["is_total"] or not _name(item["title"]) or source["role"] != DocumentRole.CALCULATION:
                raise ValueError("Калькуляция должна содержать строки работ с названиями")
        for expense in work_items:
            if expense["document_id"] != doc["document_id"] or expense["is_total"]:
                continue
            title = _name(expense["title"])
            if not title:
                continue
            if any(_name(item["title"]) == title for item in approved):
                continue
            matches = [
                item for item in approved
                if expense["task_number"] and item["task_number"] == expense["task_number"]
            ]
            if len(matches) > 1:
                raise ValueError(f"Неоднозначный номер расхода: {expense['task_number']}")
            if matches:
                expected = matches[0]
                result = _finding(
                    FindingType.EXPENSE_NAME_MISMATCH, [expense, expected], confidence,
                    f"Название расхода отличается от калькуляции: {expense['title']}.",
                    "Проверить название и соответствие позиции калькуляции.",
                    expected["title"], expense["title"],
                )
            else:
                result = _finding(
                    FindingType.EXTRA_EXPENSE, [expense, *approved], confidence,
                    f"Расход не найден в калькуляции периода: {expense['title']}.",
                    "Проверить согласование расхода и формулировку названия.",
                    None, expense["title"],
                )
            result["manual_review"] = True
            findings.append(result)

    for proof in context["expense_proofs"]:
        expense = expense_by_id(proof["expense_item_id"])
        # Отсутствие записи означает неизвестную связь, пустой evidence означает проверенное отсутствие
        missing = not proof["evidence"]
        for reference in proof["evidence"]:
            doc = document_by_id(reference["document_id"])
            if reference["page"] < 1 or not reference["quote"].strip():
                raise ValueError("Для подтверждения нужны страница и цитата")
            if not Path(doc["path"]).is_file():
                missing = True
        if missing:
            findings.append(_finding(
                FindingType.EXPENSE_WITHOUT_PROOF, [expense], confidence,
                "Не найдено одно или несколько подтверждений расхода.",
                "Приложить недостающие подтверждающие документы.",
            ))

    seen = set()
    for pair in context["total_pairs"]:
        left = item_by_id(pair["expected_item_id"])
        right = item_by_id(pair["actual_item_id"])
        key = tuple(sorted((left["item_id"], right["item_id"])))
        if key in seen:
            continue
        seen.add(key)
        for item in (left, right):
            document_by_id(item["document_id"])
        if not left["is_total"] or not right["is_total"] or left["document_id"] == right["document_id"]:
            raise ValueError("Для сравнения нужны итоги двух разных документов")
        if left["cost"] is None or right["cost"] is None:
            continue
        expected, actual = _number(left["cost"]), _number(right["cost"])
        if abs(expected - actual) > tolerance:
            findings.append(_finding(
                FindingType.TOTAL_MISMATCH, [left, right], confidence,
                f"Итоги документов расходятся: {_text(expected)} и {_text(actual)} руб.",
                "Сверить итоги документов за один период.",
                _text(expected), _text(actual),
            ))
    return findings
