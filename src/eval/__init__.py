"""Сравнение ожидаемых и фактических несоответствий.

Пункт ТЗ: разметка заранее известных несоответствий в разделе "Исходные данные" и сверка с разделом "Примеры несоответствий".
Это оценка качества, а не проверка для специалиста: сколько примеров найдено, пропущено и лишних.
Ошибки сам модуль не ищет.
Владелец: Дмитрий.

Вход: expected: list[Finding], actual: list[Finding].
Совпадение пары считается по (type, expected, actual), не по finding_id.
Выход: EvalSummary с полями found: int, missed: int, unexpected: int.
"""

from collections import Counter

from contracts import EvalSummary, Finding


def compare(expected: list[Finding], actual: list[Finding]) -> EvalSummary:
    expected_counts = Counter((item["type"], item["expected"], item["actual"]) for item in expected)
    actual_counts = Counter((item["type"], item["expected"], item["actual"]) for item in actual)
    found = (expected_counts & actual_counts).total()
    return {
        "found": found,
        "missed": len(expected) - found,
        "unexpected": len(actual) - found,
    }
