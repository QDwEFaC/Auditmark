"""Проверка часов, ставок, итогов, пропусков и повторов.

Пункт ТЗ: "Этап 3. Проверка расчетов" и числовые строки раздела "Примеры несоответствий".
Часы на ставку, итог против суммы строк, разные итоги двух документов, повтор одного task_number внутри одного документа.
labor_mismatch только у пары same_work, которую уже дал match.
numeric_anomaly: отрицательное число часов, ставки или стоимости, либо нулевая ставка при ненулевой стоимости. Если случай уже покрыт более точным типом, numeric_anomaly не ставится.
Пропуск работы между документами сюда не входит: это missing_in_report у match.
Расходы, отдельно от работ: expense_without_proof, expense_name_mismatch против калькуляции, extra_expense. Сумма чека, один файл на несколько строк и повтор чека в эти дни не входят.
Не решать, совпадают ли формулировки.
Владелец: Сергей.

Вход: list[WorkItem], list[Alignment].
Выход: list[Finding], и только типы из CALC_FINDING_TYPES:
cost_not_hours_times_rate, total_mismatch, duplicate_item, numeric_anomaly, labor_mismatch,
expense_without_proof, expense_name_mismatch, extra_expense.
Пороги: sch/thresholds.json.
Ожидание для примеров ТЗ: sch/examples/hours_rate_findings.json и total_findings.json.
"""

from contracts import Alignment, Finding, WorkItem


def check(work_items: list[WorkItem], alignments: list[Alignment]) -> list[Finding]:
    raise NotImplementedError("calc")
