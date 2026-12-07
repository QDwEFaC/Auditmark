"""Сопоставление одной и той же работы в разных документах.

Пункт ТЗ: "Этап 2. Сопоставление документов".
Связать одну работу в заявке, калькуляции, постановке и отчете при разных формулировках.
Пропуск работы или требования в отчете это missing_in_report. Лишняя работа отчета это extra_in_report.
Расхождение номера, названия, срока и категории пишется в field_mismatches у пары same_work.
Перефраз согласованного названия не является title_mismatch.
Содержательный разрыв постановки и результата это relation uncertain, не Finding.
Не считать часы и не сопоставлять строки расходов: часы отдаются в calc через same_work, расходы считает calc.
Владелец: Александр.
Без карты достаточно сравнения строк и номеров. Эмбеддинги включаются отдельно.
Тест пути с моделью лежит в tests/models и не входит в обычный pytest.

Вход: list[WorkItem].
Выход: list[Alignment].
relation только из Relation: same_work, missing_in_report, extra_in_report, uncertain.
field_mismatches только из FieldMismatch: id_mismatch, title_mismatch, deadline_mismatch, category_mismatch.
Для relation, отличного от same_work, field_mismatches пустой.
"""

from contracts import Alignment, WorkItem


def match(work_items: list[WorkItem]) -> list[Alignment]:
    raise NotImplementedError("match")
