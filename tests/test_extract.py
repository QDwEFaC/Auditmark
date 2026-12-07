"""Извлечение читает текст страниц и возвращает работы со цитатой из этого текста."""

from contracts import Package, WorkItem
from extract import extract

from helpers import CALC_TEXT, SPEC_TEXT, validate


def package_with(*documents: tuple[str, str, str]) -> dict:
    return {
        "package_id": "extract-case",
        "documents": [
            {
                "document_id": document_id,
                "role": role,
                "path": f"{document_id}.txt",
                "pages": [{"page": 1, "text": text}],
            }
            for document_id, role, text in documents
        ],
    }


def by_task(items: list[dict], number: str) -> dict:
    found = [item for item in items if item.get("task_number") == number]
    assert len(found) == 1
    return found[0]


def test_extract_reads_hours_rate_cost_and_total():
    package = package_with(("calculation", "calculation", CALC_TEXT))
    validate(package, Package)

    items = extract(package)

    assert items
    for item in items:
        validate(item, WorkItem)
        assert item["document_id"] == "calculation"
        assert item["page"] == 1
        assert item["quote"] in CALC_TEXT

    twelve = by_task(items, "1")
    assert twelve["labor_hours"] == 12
    assert twelve["hourly_rate"] == 2000
    assert twelve["cost"] == 30000
    assert twelve["is_total"] is False

    five = by_task(items, "2")
    assert five["labor_hours"] == 5
    assert five["hourly_rate"] == 2000
    assert five["cost"] == 15000

    totals = [item for item in items if item.get("is_total")]
    assert len(totals) == 1
    assert totals[0]["cost"] == 240000


def test_extract_reads_task_number_and_title_from_specification():
    package = package_with(("specification", "specification", SPEC_TEXT))

    items = extract(package)

    maps = by_task(items, "3.2")
    assert "карт" in maps["title"].lower()
    assert maps["quote"] in SPEC_TEXT

    missing = by_task(items, "5.4")
    assert "макет" in missing["quote"].lower()
