"""
  проверяет путь match с нейросетевыми моделями. Три теста идут по каждой из шести моделей реестра: эталон из 100 пар,
  ключевые случаи и разделение одной работы и разных работ на 140 контрольных парах. Еще четырнадцать проверяют на модели
  по умолчанию отдельные ситуации: перефраз одной работы связывается, а работа с тем же номером, но другим смыслом уходит
  в uncertain. Тесты запускаются только с AUDITMARK_GPU=1, всего их 32.
"""

import json

import pytest

import match as matcher
from contracts import Alignment
from match import GAP_MAX_SCORE, MODEL_LINK_MIN_SCORE, match

from helpers import SCH, load_json, validate
from test_match import example_items, linked, settled, work

MODEL = json.loads(matcher.MODELS.read_text(encoding="utf-8"))["default"]
SAME_MIN = 0.75

MAPS = "Разработать карту коммуникаций с подписчиком"
SCHEME = "Подготовлена схема общения с подписной базой"
SUPPORT = "Техническая поддержка личного кабинета"
CONSULT = "Консультация экспортеров по личному кабинету на выставке"
BREAKFAST = "Организация делового завтрака"
REQUIREMENT = "Разработать карту коммуникаций: сегменты подписчиков, сценарии и тексты"
MEETING = "Проведена встреча с подрядчиком по вопросам рекламы"
STATS = "Собрать статистику открытий рассылки"
HEADCOUNT = "В отчете указана только численность базы"


@pytest.fixture(autouse=True)
def embeddings(monkeypatch):
    monkeypatch.setenv("AUDITMARK_EMBEDDINGS", "1")


def checked(alignments: list[dict]) -> list[dict]:
    for alignment in alignments:
        validate(alignment, Alignment)
    return alignments


def relations(alignments: list[dict]) -> list[str]:
    return [alignment["relation"] for alignment in alignments]


def known_models() -> list[str]:
    return sorted(json.loads(matcher.MODELS.read_text(encoding="utf-8"))["models"])


def area(positives, negatives) -> float:
    positives, negatives = list(positives), list(negatives)
    won = sum((positive > negative) + 0.5 * (positive == negative) for positive in positives for negative in negatives)
    return won / (len(positives) * len(negatives))


def test_default_model_and_thresholds(monkeypatch):
    monkeypatch.delenv(matcher.EMBEDDING_MODEL_FLAG, raising=False)

    assert matcher.embedding_model() == {"name": MODEL, "floor": 0.178, "ceiling": 0.876, "prefix": "categorize: "}
    assert (GAP_MAX_SCORE, MODEL_LINK_MIN_SCORE) == (0.5, 0.9)


@pytest.mark.parametrize("name", known_models())
def test_benchmark_holds_for_every_registered_model(name, monkeypatch, thresholds):
    monkeypatch.setenv(matcher.EMBEDDING_MODEL_FLAG, name)
    cases = load_json(SCH / "examples" / "match_pairs.json")
    alignments = checked(match(example_items()))

    assert all(settled(case, alignments, thresholds["match_same_work_min_score"]) for case in cases)


@pytest.mark.parametrize("name", known_models())
def test_registered_models_separate_control_pairs(name, monkeypatch):
    monkeypatch.setenv(matcher.EMBEDDING_MODEL_FLAG, name)
    pairs = load_json(SCH / "examples" / "embedding_pairs.json")
    meaning = matcher._Meaning([text for group in pairs.values() for pair in group for text in pair])

    def cosine(pair: list[str]) -> float:
        return float(meaning.vectors[pair[0]] @ meaning.vectors[pair[1]])

    assert area(map(cosine, pairs["same_work"]), map(cosine, pairs["other_work"])) >= 0.7
    assert area(map(cosine, pairs["same_result"]), map(cosine, pairs["other_result"])) >= 0.85


@pytest.mark.parametrize("name", known_models())
def test_registered_models_keep_the_key_cases(name, monkeypatch):
    monkeypatch.setenv(matcher.EMBEDDING_MODEL_FLAG, name)
    paraphrase = [
        work("app-1", "application", title="Внедрение CRM-системы"),
        work("report-1", "report", title="CRM-система внедрена"),
    ]
    alike = [
        work("spec-support", "specification", task_number="4.1", title=SUPPORT),
        work("report-consult", "report", task_number="7.2", title=CONSULT),
    ]
    apart = [
        work("spec-8", "specification", task_number="8.1", title="Внедрение CRM-системы"),
        work("report-9", "report", task_number="9.1", title="Пресс-тур для иностранных журналистов"),
    ]
    replaced = [
        work("spec-3", "specification", task_number="3.2", title=MAPS, result_requirements=REQUIREMENT),
        work("report-3", "report", task_number="3.2", title=MEETING, completed_work=MEETING),
    ]

    assert relations(checked(match(paraphrase))) == ["same_work"]
    assert relations(checked(match(alike))) == ["uncertain"]
    assert relations(checked(match(apart))) == ["missing_in_report", "extra_in_report"]
    assert relations(checked(match(replaced))) == ["uncertain"]


def test_paraphrase_linked_by_meaning():
    application = work("app-1", "application", title="Внедрение CRM-системы")
    report = work("report-1", "report", title="CRM-система внедрена")

    alignments = checked(match([application, report]))

    assert relations(alignments) == ["same_work"]
    assert SAME_MIN <= alignments[0]["score"] <= 1
    assert alignments[0]["field_mismatches"] == []


def test_model_link_does_not_claim_containment():
    spec = work("spec-4", "specification", task_number="4.2", title="Организация делового завтрака")
    calc = work("calc-7", "calculation", task_number="7.2", title="Проведен деловой завтрак", labor_hours=4)

    alignments = checked(match([spec, calc]))

    assert relations(alignments) == ["same_work", "missing_in_report"]
    assert MODEL_LINK_MIN_SCORE <= alignments[0]["score"] <= 1
    assert "входит в длинное" not in alignments[0]["note"]
    assert "близки по смыслу" in alignments[0]["note"]


def test_distant_paraphrase_keeps_number_link():
    spec = work("spec-maps", "specification", task_number="3.2", title=MAPS)
    report = work("report-maps", "report", task_number="3.2", title=SCHEME)

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["same_work"]
    assert alignments[0]["score"] == SAME_MIN
    assert alignments[0]["field_mismatches"] == []


def test_similar_words_other_meaning():
    spec = work("spec-support", "specification", task_number="4.1", title=SUPPORT)
    report = work("report-consult", "report", task_number="7.2", title=CONSULT)

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["uncertain"]
    assert 0 < alignments[0]["score"] < SAME_MIN
    assert SUPPORT in alignments[0]["note"] and CONSULT in alignments[0]["note"]


def test_close_wording_other_work_not_merged():
    spec = work("spec-7", "specification", task_number="7.1", title="Подготовить пресс-релиз о выставке")
    report = work("report-8", "report", task_number="8.1", title="Подготовить каталог участников выставки")

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["uncertain"]
    assert alignments[0]["score"] < SAME_MIN


def test_unrelated_stay_apart():
    spec = work("spec-8", "specification", task_number="8.1", title="Внедрение CRM-системы")
    report = work("report-9", "report", task_number="9.1", title="Пресс-тур для иностранных журналистов")

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["missing_in_report", "extra_in_report"]
    assert all(alignment["score"] >= SAME_MIN for alignment in alignments)


def test_number_matches_but_title_replaced():
    calc = work("calc-3", "calculation", task_number="3.2", title=MAPS, labor_hours=4)
    table = work("fin-3", "finansovyy-otchet", task_number="3.2", title=BREAKFAST, labor_hours=4)

    alignments = checked(match([calc, table]))
    doubt = linked(alignments, "uncertain", "calc-3", "fin-3")[0]

    assert not linked(alignments, "same_work")
    assert doubt["score"] < SAME_MIN
    assert MAPS in doubt["note"] and BREAKFAST in doubt["note"]


def test_letter_mark_keeps_first_block_apart():
    letter = "Страница на основе базового шаблона - Верстка M макета лендинга (до 4-х секций)"
    first = "Страница на основе базового шаблона - Сборка первого блока"
    calc = [
        work("calc-1", "calculation", task_number="7.1.1", title=first, labor_hours=1),
        work("calc-2", "calculation", task_number="7.1.3", title=letter, labor_hours=1),
    ]
    table = [work("fin-2", "finansovyy-otchet", task_number="2", title=letter, labor_hours=1)]

    alignments = checked(match(calc + table))

    assert [a["item_ids"] for a in linked(alignments, "same_work")] == [["calc-2", "fin-2"]]


def test_exact_match_beats_near_match():
    letter = "Страница на основе базового шаблона - Верстка M макета лендинга (до 4-х секций)"
    design = "Иллюстрации к статьям блога - Верстка M макета лендинга (до 4-х секций)"
    calc = [
        work("calc-1", "calculation", task_number="7.1.3", title=letter, labor_hours=1),
        work("calc-2", "calculation", task_number="7.1.6", title=design, labor_hours=1),
    ]
    table = [work("fin-2", "finansovyy-otchet", task_number="2", title=letter, labor_hours=1)]

    alignments = checked(match(calc + table))

    assert [a["item_ids"] for a in linked(alignments, "same_work")] == [["calc-1", "fin-2"]]


def test_result_off_the_requirement():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS,
                result_requirements=REQUIREMENT)
    report = work("report-3", "report", task_number="3.2", title=MEETING, completed_work=MEETING)

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["uncertain"]
    assert alignments[0]["score"] < GAP_MAX_SCORE
    note = alignments[0]["note"]
    assert MAPS in note and MEETING in note


def test_result_covers_requirement():
    spec = work("spec-3", "specification", task_number="3.2", title=MAPS,
                result_requirements=REQUIREMENT)
    done = "Подготовлена схема общения с подписной базой: три сегмента и восемь сценариев"
    report = work("report-3", "report", task_number="3.2", title=SCHEME, completed_work=done)

    alignments = checked(match([spec, report]))

    assert relations(alignments) == ["same_work"]
    assert alignments[0]["field_mismatches"] == []


def test_examples_hold_with_model(thresholds):
    cases = load_json(SCH / "examples" / "match_pairs.json")
    alignments = checked(match(example_items()))

    assert all(settled(case, alignments, thresholds["match_same_work_min_score"]) for case in cases)
    assert len(linked(alignments, "uncertain")) == 21


def test_env_flag(monkeypatch):
    spec = work("spec-3", "specification", task_number="3.2", title=STATS,
                result_requirements=STATS)
    report = work("report-3", "report", task_number="3.2", title=HEADCOUNT,
                  completed_work=HEADCOUNT)

    with_model = checked(match([spec, report]))
    monkeypatch.delenv("AUDITMARK_EMBEDDINGS")
    without = match([spec, report])

    assert relations(with_model) == ["uncertain"]
    assert relations(without) == ["same_work"]
