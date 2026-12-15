import json
import sys

import pytest

import match as matcher
from contracts import Alignment, FieldMismatch
from match import match

from helpers import SCH, load_json, validate

MAPS = "Разработать карту коммуникаций с подписчиком"
SCHEME = "Подготовлена схема общения с подписной базой"
LAYOUTS = "Передать заказчику исходные макеты рассылки"
S_SIZE = "Верстка S макета лендинга (до 2-х секций)"
M_SIZE = "Верстка M макета лендинга (до 4-х секций)"


def work(item_id: str, document_id: str, **fields) -> dict:
    item = {
        "item_id": item_id,
        "document_id": document_id,
        "page": 1,
        "quote": f"цитата {item_id}",
        "task_number": None,
        "title": None,
        "category": None,
        "deadline": None,
        "labor_hours": None,
        "hourly_rate": None,
        "cost": None,
        "result_requirements": None,
        "completed_work": None,
        "is_total": False,
        "confidence": 0.95,
    }
    item.update(fields)
    return item


def linked(alignments: list[dict], relation: str, *item_ids: str) -> list[dict]:
    wanted = set(item_ids)
    return [
        alignment
        for alignment in alignments
        if alignment["relation"] == relation and wanted <= set(alignment["item_ids"])
    ]


def example_items() -> list[dict]:
    items = []
    for case in load_json(SCH / "examples" / "match_pairs.json"):
        items.append(case["left"])
        if case["right"] is not None:
            items.append(case["right"])
    return items


def test_match_known_pairs(thresholds):
    alignments = match(example_items())

    assert alignments
    for alignment in alignments:
        validate(alignment, Alignment)

    same = linked(alignments, "same_work", "spec-maps", "report-maps")
    assert same
    assert same[0]["score"] >= thresholds["match_same_work_min_score"]

    assert not linked(alignments, "same_work", "spec-support", "report-consult")
    assert linked(alignments, "missing_in_report", "spec-only")


def settled(case: dict, alignments: list[dict], same_min: float) -> bool:
    ids = {case["left"]["item_id"]}
    if case["right"] is not None:
        ids.add(case["right"]["item_id"])
    covering = [alignment for alignment in alignments if ids <= set(alignment["item_ids"])]
    chosen = next(
        (alignment for alignment in covering if alignment["relation"] == case["expect_relation"]),
        covering[0] if covering else None,
    )
    if chosen is None or chosen["relation"] != case["expect_relation"]:
        return False
    if case["expect_relation"] != "same_work":
        return True
    return chosen["score"] >= same_min and "title_mismatch" not in chosen["field_mismatches"]


def test_examples(thresholds):
    cases = load_json(SCH / "examples" / "match_pairs.json")
    alignments = match(example_items())
    same_min = thresholds["match_same_work_min_score"]
    gaps = [case for case in cases if case["case_id"].startswith("uncertain-gap")]

    assert all(
        settled(case, alignments, same_min) for case in cases if case not in gaps
    )
    assert len(gaps) == 6
    for case in gaps:
        ids = [case["left"]["item_id"], case["right"]["item_id"]]
        assert linked(alignments, "same_work", *ids)[0]["score"] >= same_min


def test_deadline_and_paraphrase():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS,
                deadline="20.11.2026", category="Рассылки")
    calc = work("calc-3", "calculation", task_number="Задача 3.2.", title=MAPS,
                deadline="21.11.2026", category="Рассылки", labor_hours=12)
    report = work("report-3", "report", task_number="3,2", title=SCHEME,
                  deadline="20.11.2026", category="Рассылки")

    alignments = match([spec, calc, report])

    assert linked(alignments, "same_work", "spec-3", "report-3")[0]["field_mismatches"] == []
    pair = linked(alignments, "same_work", "spec-3", "calc-3")[0]
    assert pair["field_mismatches"] == ["deadline_mismatch"]
    assert "20.11.2026" in pair["note"] and "21.11.2026" in pair["note"]
    assert not linked(alignments, "missing_in_report")


def test_same_date_spelled_differently():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS,
                deadline="30 ноября 2025 г.")
    calc = work("calc-3", "calculation", task_number="3.2", title=MAPS,
                deadline="30.11.2025", labor_hours=12)

    alignments = match([spec, calc])

    assert linked(alignments, "same_work", "spec-3", "calc-3")[0]["field_mismatches"] == []


def test_id_mismatch():
    application = [
        work("app-4", "application", task_number="1.4", title=MAPS),
        work("app-9", "application", task_number="9.1", title="Организация делового завтрака"),
    ]
    spec = [
        work("spec-3", "specification", task_number="3.2", title=MAPS),
        work("spec-9", "specification", task_number="9.1", title="Организация делового завтрака"),
    ]

    alignments = match(application + spec)
    moved = linked(alignments, "same_work", "app-4", "spec-3")[0]

    assert moved["field_mismatches"] == ["id_mismatch"]
    assert moved["score"] >= 0.75
    assert "1.4" in moved["note"] and "3.2" in moved["note"]
    assert linked(alignments, "same_work", "app-9", "spec-9")[0]["field_mismatches"] == []


def test_own_numbering():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS)
    calc = work("calc-2", "calculation", task_number="2", title=MAPS)

    alignments = match([spec, calc])

    assert linked(alignments, "same_work", "spec-3", "calc-2")[0]["field_mismatches"] == []


# R24. Сквозной номер строки финансовой таблицы не заменяет номер пункта калькуляции.
def test_renumbered_table():
    calc = [
        work("calc-1", "calculation", task_number="1", title="Обзор ассортимента магазина"),
        work("calc-5", "calculation", task_number="5", title="Оплата сервиса рассылок"),
    ]
    table = [
        work("fin-1", "finansovyy-otchet", task_number="1", title="Оплата сервиса рассылок",
             labor_hours=1),
        work("fin-5", "finansovyy-otchet", task_number="5", title="Обзор ассортимента магазина",
             labor_hours=1),
    ]

    alignments = match(calc + table)
    moved = linked(alignments, "same_work", "calc-1", "fin-5")[0]
    swapped = linked(alignments, "same_work", "calc-5", "fin-1")[0]

    assert moved["field_mismatches"] == ["id_mismatch"] and moved["score"] >= 0.75
    assert swapped["field_mismatches"] == ["id_mismatch"]
    assert "1 в calculation" in moved["note"] and "5 в finansovyy-otchet" in moved["note"]
    assert linked(alignments, "uncertain", "calc-1", "fin-1")
    assert linked(alignments, "uncertain", "calc-5", "fin-5")
    assert not linked(alignments, "same_work", "calc-1", "fin-1")
    assert [sorted(a["item_ids"]) for a in linked(alignments, "missing_in_report")] == [
        ["calc-1", "fin-5"], ["calc-5", "fin-1"],
    ]


def test_same_number_other_markers():
    calc = work("calc-1", "calculation", task_number="1", title=S_SIZE, labor_hours=2)
    table = work("fin-1", "finansovyy-otchet", task_number="1", title=M_SIZE, labor_hours=1)

    pair = linked(match([calc, table]), "same_work", "calc-1", "fin-1")[0]

    assert pair["field_mismatches"] == ["title_mismatch"]
    assert 0.6 <= pair["score"] < 0.75
    assert S_SIZE in pair["note"] and M_SIZE in pair["note"]


def test_other_letter_without_common_numbering():
    spec = work("spec-5", "specification", task_number="5", title="Подготовить письмо А")
    report = work("report-5", "report", task_number="5", title="Подготовлено письмо Б")

    alignments = match([spec, report])

    assert not linked(alignments, "same_work")
    doubt = linked(alignments, "uncertain", "spec-5", "report-5")[0]
    assert "разные обозначения" in doubt["note"]


def test_other_letter_where_numbering_is_shared():
    spec = [
        work("spec-4", "specification", task_number="4", title="Подготовить презентацию"),
        work("spec-5", "specification", task_number="5", title="Подготовить письмо А"),
    ]
    report = [
        work("report-4", "report", task_number="4", title="Подготовлена презентация"),
        work("report-5", "report", task_number="5", title="Подготовлено письмо Б"),
    ]

    pair = linked(match(spec + report), "same_work", "spec-5", "report-5")[0]

    assert pair["field_mismatches"] == ["title_mismatch"]
    assert "письмо А" in pair["note"] and "письмо Б" in pair["note"]


def test_other_digits_without_common_words():
    calc = work("calc-1", "calculation", task_number="1", labor_hours=1,
                title="Поставка оборудования по наряду от 03.02.2024 № 14")
    table = work("fin-1", "finansovyy-otchet", task_number="1", labor_hours=1,
                 title="Обслуживание комплекса за период с 05 марта 2024")

    alignments = match([calc, table])

    assert not linked(alignments, "same_work")
    assert "разные обозначения" in linked(alignments, "uncertain", "calc-1", "fin-1")[0]["note"]


def test_lone_number_without_similar_title():
    calc = work("calc-1", "calculation", task_number="1",
                title="Аренда конференц-зала на два дня", labor_hours=4)
    table = work("fin-1", "finansovyy-otchet", task_number="1",
                 title="Подготовка программы мероприятия", labor_hours=1)

    alignments = match([calc, table])

    assert not linked(alignments, "same_work", "calc-1", "fin-1")
    assert "не похожи" in linked(alignments, "uncertain", "calc-1", "fin-1")[0]["note"]


def test_finance_row_and_report_line_about_another_work():
    table = work("fin-1", "finansovyy-otchet", task_number="1", labor_hours=1,
                 title="Плановое (профилактическое) обслуживание складского комплекса")
    report = [
        work("report-1", "report", task_number="1", title="Инвентаризация стеллажа zone-a01",
             completed_work="Стеллажи пересчитаны"),
        work("report-2", "report", task_number="2", title="Инвентаризация стеллажа zone-a02",
             completed_work="Стеллажи пересчитаны"),
    ]

    alignments = match([table] + report)

    assert not linked(alignments, "same_work")
    assert linked(alignments, "uncertain", "fin-1", "report-1")
    assert [a["item_ids"] for a in linked(alignments, "extra_in_report")] == [["report-2"]]


def test_number_with_a_closer_work_elsewhere():
    calc = [
        work("calc-1", "calculation", task_number="1",
             title="Аренда конференц-зала на два дня", labor_hours=4),
    ]
    table = [
        work("fin-1", "finansovyy-otchet", task_number="1",
             title="Подготовка программы мероприятия", labor_hours=1),
    ]
    report = [
        work("report-1", "report", task_number="1", title="Аренда конференц-зала на два дня"),
    ]

    alignments = match(calc + table + report)

    assert [a["item_ids"] for a in linked(alignments, "same_work")] == [["calc-1", "report-1"]]
    assert len(linked(alignments, "uncertain")) == 2


def test_look_alike_under_other_numbers():
    spec = work("spec-4", "specification", task_number="4.1",
                title="Техническая поддержка личного кабинета")
    report = work("report-7", "report", task_number="7.2",
                  title="Консультация экспортеров по личному кабинету на выставке")

    alignments = match([spec, report])

    assert not linked(alignments, "same_work")
    doubt = linked(alignments, "uncertain", "spec-4", "report-7")[0]
    assert "4.1" in doubt["note"] and "7.2" in doubt["note"]
    assert not linked(alignments, "missing_in_report")


def test_sections_running_in_parallel():
    spec = [
        work("spec-12-1", "specification", task_number="12.1", title="Тон писем от лица Центра"),
        work("spec-12-2", "specification", task_number="12.2", title="UTM-метки ссылок в рассылке"),
        work("spec-12-3", "specification", task_number="12.3",
             title="Дайджест мер поддержки для подписчиков"),
    ]
    report = [
        work("report-13-1", "report", task_number="13.1", title="Тон выступления для открытия стенда"),
        work("report-13-2", "report", task_number="13.2", title="UTM-метки баннеров на сайте выставки"),
        work("report-13-3", "report", task_number="13.3",
             title="Памятка по мерам поддержки для раздачи на стенде"),
    ]

    alignments = match(spec + report)

    pairs = (("spec-12-1", "report-13-1"), ("spec-12-2", "report-13-2"), ("spec-12-3", "report-13-3"))
    for left, right in pairs:
        doubt = linked(alignments, "uncertain", left, right)[0]
        assert "Разделы 12 и 13 идут параллельно" in doubt["note"]
        assert "Похожие названия" not in doubt["note"]
    assert not linked(alignments, "same_work")
    assert not linked(alignments, "missing_in_report")


def test_short_title_inside_longer_one():
    spec = work("spec-3", "specification", task_number="3.3",
                title="Настройка площади склада, 2 ярус, 3 закрытые стеллажи (тупик)")
    calc = work("calc-2", "calculation", task_number="2",
                title="Настройка 3 закрытые стеллажи (тупик)", labor_hours=4)

    pair = linked(match([spec, calc]), "same_work", "spec-3", "calc-2")[0]

    assert pair["score"] >= 0.75
    assert pair["field_mismatches"] == []
    assert "входит в длинное" in pair["note"]


def test_two_word_title_stays_on_its_own():
    spec = work("spec-8", "specification", task_number="3.8",
                title="Техническая поддержка личного кабинета")
    calc = work("calc-8", "calculation", task_number="8", title="Техническая поддержка", labor_hours=4)

    assert not linked(match([spec, calc]), "same_work")


def test_number_link_wins():
    internet = "Настройка рекламной кампании в интернете"
    social = "Настройка рекламной кампании в соцсетях"
    calc = [
        work("calc-2", "calculation", task_number="2", title=social, labor_hours=4),
        work("calc-3", "calculation", task_number="3", title=internet, labor_hours=4),
    ]
    report = [
        work("report-2", "report", task_number="2", title=social),
        work("report-3", "report", task_number="3", title=internet),
    ]

    alignments = match(calc + report)

    assert not linked(alignments, "same_work", "calc-3", "report-2")
    assert not linked(alignments, "same_work", "calc-2", "report-3")
    assert len(linked(alignments, "same_work")) == 2


def test_letter_tells_items_apart():
    calc = [
        work("calc-1", "calculation", task_number="1", title=S_SIZE, labor_hours=2),
        work("calc-2", "calculation", task_number="2", title=M_SIZE, labor_hours=4),
    ]
    table = [
        work("fin-9", "finansovyy-otchet", task_number="9", title=M_SIZE, labor_hours=1),
    ]

    alignments = match(calc + table)

    assert linked(alignments, "same_work", "calc-2", "fin-9")[0]["field_mismatches"] == ["id_mismatch"]
    assert not linked(alignments, "same_work", "calc-1", "fin-9")


def test_extra_work():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS)
    report = work("report-3", "report", task_number="3.2", title=SCHEME)
    extra = work("report-9", "report", task_number="9.1", title="Организация делового завтрака")

    alignments = match([spec, report, extra])

    pairs = linked(alignments, "extra_in_report", "report-9")
    assert len(pairs) == 1
    assert pairs[0]["item_ids"] == ["report-9"]
    assert pairs[0]["score"] >= 0.75
    assert not linked(alignments, "missing_in_report")


def test_missing_once():
    spec = work("spec-5", "specification", task_number="5.4", title=LAYOUTS)
    calc = work("calc-5", "calculation", task_number="5.4",
                title="Передача исходных макетов рассылки заказчику", labor_hours=8)
    report = work("report-3", "report", task_number="3.2", title=SCHEME)

    alignments = match([spec, calc, report])
    missing = linked(alignments, "missing_in_report", "spec-5")

    assert len(missing) == 1
    assert set(missing[0]["item_ids"]) == {"spec-5", "calc-5"}
    assert len({a["alignment_id"] for a in alignments}) == len(alignments)


def test_other_rows_stay_out():
    total = work("calc-total", "calculation", quote="Итого: 240000 руб.", cost=240000, is_total=True)
    expense = work("exp-5", "expense", task_number="5.4", title=LAYOUTS)
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS)
    report = work("report-3", "report", task_number="3.2", title=SCHEME)

    alignments = match([total, expense, spec, report])

    assert [a["relation"] for a in alignments] == ["same_work"]


def test_column_number_stays_out():
    calc = work("calc-1", "calculation", task_number="1", title="Обзор ассортимента магазина")
    header = work("fin-1", "finansovyy-otchet", task_number="1", title="2",
                  quote="1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9", labor_hours=4)
    form = work("fin-1a", "finansovyy-otchet", task_number="1", title="1a",
                quote="Утверждена приказом по складу", labor_hours=1)

    alignments = match([calc, header, form])

    assert [(a["relation"], a["item_ids"]) for a in alignments] == [("missing_in_report", ["calc-1"])]


def test_row_without_title_is_read_by_quote():
    calc = work("calc-3", "calculation", task_number="3", title=None,
                quote="3 | Разработка каталога к выставке | комплект | 4 | 16 000,00", labor_hours=4)
    report = work("report-3", "report", task_number="3", title="Каталог к выставке разработан")

    alignments = match([calc, report])

    assert [a["relation"] for a in alignments] == ["same_work"]
    assert alignments[0]["field_mismatches"] == []


def test_row_without_title_and_quote_stays_out():
    empty = work("calc-5", "calculation", task_number="5", title=None, quote=None)
    report = work("report-5", "report", task_number="5", title="Подготовлены материалы")

    alignments = match([empty, report])

    assert [(a["relation"], a["item_ids"]) for a in alignments] == [("extra_in_report", ["report-5"])]


def test_note_drops_empty_cells_of_the_quote():
    calc = work("calc-1", "calculation", title=None,
                quote=" |  |  | Обслуживание складской техники | 1 | 12 500,00",
                labor_hours=1)
    report = work("report-1", "report", task_number="4.1", title="Организация делового завтрака")

    missing = linked(match([calc, report]), "missing_in_report", "calc-1")[0]

    expected = "В отчете нет работы «Обслуживание складской техники | 1 | 12 500,00»"
    assert missing["note"] == expected


def test_role_by_fields():
    spec = work("s-5", "postanovka.pdf", task_number="5.4", title=LAYOUTS,
                result_requirements="Исходные макеты рассылки")
    report = work("r-5", "otchet.pdf", task_number="5.4", title="Макеты переданы заказчику",
                  completed_work="Макеты переданы")
    other = work("x-1", "prilozhenie.pdf", task_number="1", title="Непонятная строка")

    alignments = match([spec, report, other])

    assert linked(alignments, "same_work", "s-5", "r-5")
    assert not [a for a in alignments if "x-1" in a["item_ids"]]


def test_rows_of_one_document_with_different_roles_stay_apart():
    items = [
        work("akt-1", "akt.pdf", task_number="3", title="Печать буклетов", labor_hours=2),
        work("akt-2", "akt.pdf", task_number="4", title="Разработка плана рассылок", labor_hours=1),
        work("akt-3", "akt.pdf", task_number="4", title="Схема общения подготовлена",
             completed_work="Схема общения"),
        work("report-1", "report", task_number="3", title="Печать буклетов"),
    ]

    alignments = match(items)

    assert [(a["relation"].value, a["item_ids"]) for a in alignments] == [
        ("same_work", ["akt-1", "report-1"]),
        ("missing_in_report", ["akt-2"]),
        ("extra_in_report", ["akt-3"]),
    ]


def test_second_report_does_not_break_the_number_check():
    items = [
        work("spec-1", "specification", task_number="1", title="Аренда зала"),
        work("report-1", "report", task_number="1", title="Организация приема"),
        work("report-2", "otchet-noyabr.pdf", task_number="1", title="Организация приема",
             completed_work="Организация приема"),
    ]

    alignments = match(items)

    assert {(a["relation"].value, *a["item_ids"]) for a in alignments} == {
        ("same_work", "spec-1", "report-1"),
        ("same_work", "spec-1", "report-2"),
    }


def test_links_do_not_depend_on_row_order():
    items = [
        work("calc-9", "calculation", task_number="7", title="Разработка писем", labor_hours=1),
        work("spec-2", "specification", task_number="9", title="Разработка писем"),
        work("report-4", "report", task_number="3", title="Разработаны письма для партнеров"),
    ]

    alignments = match(items)

    assert alignments == match(items[::-1])
    assert linked(alignments, "uncertain", "spec-2", "report-4")


def test_links_do_not_depend_on_document_order():
    table = [
        work("fin-1", "finansovyy-otchet.pdf", task_number="8", title="Печать буклетов", labor_hours=2),
        work("akt-1", "akt.pdf", task_number="2", title="Печать буклетов", labor_hours=1),
        work("report-1", "report", task_number="2", title="Печать буклетов"),
    ]

    alignments = match(table)

    assert alignments == match(table[::-1])
    assert {(a["relation"].value, *a["item_ids"]) for a in alignments} == {
        ("same_work", "akt-1", "fin-1"),
        ("same_work", "akt-1", "report-1"),
        ("same_work", "fin-1", "report-1"),
    }
    assert FieldMismatch.ID in linked(alignments, "same_work", "akt-1", "fin-1")[0]["field_mismatches"]


# R6, R19. Правило: преамбула, шапка бланка, название контрагента и строка счета не связываются с работой калькуляции по общей цифре номера и заполненным часам. Сводное название счета не становится расхождением со строкой калькуляции.
# Пункт ТЗ: "Этап 2. Сопоставление документов" связывает одну работу в заявке, калькуляции, постановке и итоговом отчете, в том числе при разной формулировке. Акт и счет в этот перечень не входят. Разная формулировка одной работы не превращает общий короткий номер в связь несвязанных строк.
# Ожидание: akt-1, akt-2, fin-1, fin-2 и inv-1 отсутствуют в alignments.
def test_preamble_party_and_invoice_line_stay_out_of_alignments():
    calc = work(
        "calc-1", "calculation", task_number="1",
        title="Ежемесячная оплата сервиса рассылок",
    )
    preamble = work(
        "akt-1", "Акт_сдачи_приемки_ноябрь-2025", task_number="1",
        title='1. В соответствии с условиями Договора от "11" июля 2025 г.',
        labor_hours=1,
    )
    director = work(
        "akt-2", "Акт_сдачи_приемки_ноябрь-2025", task_number="2",
        title="генерального директора, действующего на основании доверенности",
        labor_hours=1,
    )
    party = work(
        "fin-1", "Финансовый-отчет_CRM-за-ноябрь", task_number="1",
        title="Штатные сотрудники", labor_hours=1,
    )
    brand = work(
        "fin-2", "Финансовый-отчет_CRM-за-ноябрь", task_number="2",
        title="MindBox", labor_hours=1,
    )
    invoice = work(
        "inv-1", "Счет-на-оплату-от-10-ноября-2025-г", task_number="1",
        title="Оказание услуг по Договору от 11.07.2025 г. № К25-174 на оказание услуг по CRM",
        labor_hours=1,
    )

    alignments = match([calc, preamble, director, party, brand, invoice])
    mentioned = {item_id for alignment in alignments for item_id in alignment["item_ids"]}

    assert mentioned.isdisjoint({"akt-1", "akt-2", "fin-1", "fin-2", "inv-1"})


# R7. Прочитанный отчет без пункта, который есть в калькуляции, дает пропуск.
def test_billed_task_missing_from_the_report_is_a_gap():
    calc = work(
        "calc-4", "calculation", task_number="3.4",
        title="Разработка и запуск форм лидогенерации",
    )
    report = work(
        "report-3", "report", task_number="3.3",
        title="Разработка планов рассылок",
    )
    missing = linked(match([calc, report]), "missing_in_report")
    assert any("calc-4" in alignment["item_ids"] for alignment in missing)


# R14. Работа вне срока постановки расходится по сроку. Пункт без срока расхождением не является.
def test_analysis_outside_its_deadline_is_a_mismatch_and_an_open_item_is_not():
    analysis_spec = work(
        "spec-analysis", "specification", task_number="3.1.1",
        title="Анализ продуктов заказчика", deadline="10 дней с даты договора",
    )
    analysis_report = work(
        "report-analysis", "report", task_number="3.1.1",
        title="Анализ продуктов заказчика", deadline="ноябрь 2025",
    )
    maps_spec = work(
        "spec-maps", "specification", task_number="3.2.3",
        title="Карты триггерных коммуникаций",
    )
    maps_report = work(
        "report-maps", "report", task_number="3.2.3",
        title="Карты триггерных коммуникаций",
    )
    alignments = match([analysis_spec, analysis_report, maps_spec, maps_report])
    analysis = linked(alignments, "same_work", "spec-analysis", "report-analysis")[0]
    maps = linked(alignments, "same_work", "spec-maps", "report-maps")[0]
    assert "deadline_mismatch" in [item.value if hasattr(item, "value") else item for item in analysis["field_mismatches"]]
    assert "deadline_mismatch" not in [item.value if hasattr(item, "value") else item for item in maps["field_mismatches"]]


def test_model_flag_without_the_package_names_the_fix(monkeypatch):
    monkeypatch.setenv("AUDITMARK_EMBEDDINGS", "1")
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    matcher._embedding_model.cache_clear()
    spec = work("spec-1", "specification", task_number="1", title="Печать буклетов")

    with pytest.raises(ImportError, match="нужен sentence-transformers"):
        match([spec])


class _Point(list):
    def __matmul__(self, other):
        return sum(a * b for a, b in zip(self, other))


class _Vectors:
    def __init__(self, points: dict) -> None:
        self.points = points
        self.texts = []

    def encode(self, texts, **options):
        self.texts.extend(texts)
        return [_Point(self.points[text.removeprefix("query: ")]) for text in texts]


def registry_file(folder, models: dict, default: str):
    path = folder / "embeddings.json"
    path.write_text(json.dumps({"default": default, "models": models}), encoding="utf-8")
    return path


def test_embedding_model_comes_from_the_registry(monkeypatch, tmp_path):
    monkeypatch.setattr(
        matcher,
        "MODELS",
        registry_file(
            tmp_path,
            {"org/one": {"floor": 0.4, "ceiling": 0.9}, "org/two": {"floor": 0.2, "ceiling": 0.8, "prefix": "query: "}},
            "org/one",
        ),
    )
    monkeypatch.delenv("AUDITMARK_EMBEDDING_MODEL", raising=False)

    assert matcher.embedding_model() == {"name": "org/one", "floor": 0.4, "ceiling": 0.9, "prefix": ""}

    monkeypatch.setenv("AUDITMARK_EMBEDDING_MODEL", "org/two")

    assert matcher.embedding_model() == {"name": "org/two", "floor": 0.2, "ceiling": 0.8, "prefix": "query: "}


def test_unknown_embedding_model_lists_the_known_ones(monkeypatch, tmp_path):
    monkeypatch.setattr(
        matcher, "MODELS", registry_file(tmp_path, {"org/one": {"floor": 0.4, "ceiling": 0.9}}, "org/one")
    )
    monkeypatch.setenv("AUDITMARK_EMBEDDING_MODEL", "org/missing")

    with pytest.raises(ValueError, match="sch/embeddings.json.*org/one.*calibrate"):
        matcher.embedding_model()


def test_inverted_scale_of_a_registered_model_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(
        matcher, "MODELS", registry_file(tmp_path, {"org/one": {"floor": 0.9, "ceiling": 0.4}}, "org/one")
    )
    monkeypatch.delenv("AUDITMARK_EMBEDDING_MODEL", raising=False)

    with pytest.raises(ValueError, match="floor должен быть меньше ceiling"):
        matcher.embedding_model()


def test_shipped_registry_is_consistent():
    registry = load_json(matcher.MODELS)

    assert registry["default"] in registry["models"]
    for name, settings in registry["models"].items():
        assert settings["floor"] < settings["ceiling"], name


def test_model_scores_follow_the_scale_of_the_chosen_model(monkeypatch, tmp_path):
    monkeypatch.setattr(
        matcher,
        "MODELS",
        registry_file(
            tmp_path,
            {"org/one": {"floor": 0.4, "ceiling": 0.9}, "org/two": {"floor": 0.5, "ceiling": 1.0, "prefix": "query: "}},
            "org/one",
        ),
    )
    vectors = _Vectors({"ровно": (1.0, 0.0), "низко": (0.6, 0.8), "высоко": (0.8, 0.6), "мимо": (-0.2, 0.98)})
    monkeypatch.setattr(matcher, "_embedding_model", lambda name: vectors)
    texts = ["ровно", "низко", "высоко", "мимо"]

    monkeypatch.setenv("AUDITMARK_EMBEDDING_MODEL", "org/two")
    wide = matcher._Meaning(texts)

    assert [wide("ровно", text) for text in texts] == [1.0, 0.2, 0.6, 0.0]
    assert sorted(vectors.texts) == sorted("query: " + text for text in texts)

    monkeypatch.setenv("AUDITMARK_EMBEDDING_MODEL", "org/one")
    base = matcher._Meaning(texts)

    assert [base("ровно", text) for text in texts] == [1.0, 0.4, 0.8, 0.0]
