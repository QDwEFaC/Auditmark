"""Отдельные синтетические сценарии по вопросам МЭЦ, без данных подрядчиков"""

import json

from . import bge, bge_mec, common

CASES = [
    ("Подготовить акт оказанных услуг", "Акт оказанных услуг подготовлен", "same_work"),
    ("Оказать услуги перевода", "Услуги перевода не оказаны", "uncertain"),
    ("Провести встречу с экспортерами", "Встреча с экспортерами отменена", "uncertain"),
    ("Передать заказчику отчет о расходах", "Отчет о расходах не передан", "uncertain"),
    ("Подготовить финансовую таблицу", "Финансовая таблица не подготовлена", "uncertain"),
    ("Организовать деловую встречу", "Деловая встреча перенесена на следующий месяц", "uncertain"),
    ("Настроить рассылку", "Рассылка настроена", "same_work"),
    ("Провести консультацию", "Консультация проведена, счет не предоставлен", "same_work"),
    ("Провести вебинар", "Проведение вебинара запланировано", "uncertain"),
    ("Передать макеты", "Макеты переданы в полном объеме", "same_work"),
]


def run():
    rows = []
    for index, (requirement, result, _) in enumerate(CASES, 1):
        for role, text in (("specification", requirement), ("report", result)):
            rows.append(dict(document_id=role, item_id=f"{role}-{index}", task_number=str(index),
                             title=text, quote=text, is_total=False))
    for approach in (bge, bge_mec):
        links = approach.run(rows, common.load_limits())
        actual = {tuple(link["item_ids"]): link["relation"] for link in links}
        errors = []
        for index, (_, result, expected) in enumerate(CASES, 1):
            pair = (f"specification-{index}", f"report-{index}")
            if actual.get(pair) != expected:
                errors.append(result)
        print(approach.__name__, len(CASES) - len(errors), "/", len(CASES), errors)


def check_numbered_pairs():
    """Проверка решения при совпавшем номере без поиска кандидатов"""
    path = common.PAIRS.parent / "embedding_pairs.json"
    groups = json.loads(path.read_text(encoding="utf-8"))
    threshold = common.load_limits()["match_same_work_min_score"]
    bge._score_pairs(tuple(pair) for pairs in groups.values() for pair in pairs)
    for group, pairs in groups.items():
        expected = group.startswith("same")
        for score in (bge.similarity, bge_mec._numbered):
            passed = 0
            for source, report in pairs:
                left = dict(title=source, quote=source, document_id="specification")
                right = dict(title=report, quote=report, document_id="report")
                passed += (score(left, right) >= threshold) == expected
            print(group, score.__module__, passed, "/", len(pairs))


if __name__ == "__main__":
    run()
    check_numbered_pairs()
