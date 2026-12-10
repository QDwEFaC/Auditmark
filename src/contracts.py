"""Единственный контракт границ слоев.

Слои принимают и возвращают только эти типы. Пропущенный ключ и лишний ключ
контракту не соответствуют. Неизвестное значение пишется как None, ключ остается.
В JSON перечисление записывается своей строкой.
Пороги чисел лежат в sch/thresholds.json. Примеры лежат в sch/examples/.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import TypedDict


class DocumentRole(StrEnum):
    """Роль файла в комплекте подрядчика.

    Ingest берет роль из манифеста. Остальные слои выбирают документы по ней.
    """

    APPLICATION = "application"  # заявка на выполнение работ
    CALCULATION = "calculation"  # калькуляция: часы, ставка и стоимость
    SPECIFICATION = "specification"  # постановка задачи или техническое задание
    REPORT = "report"  # содержательный отчет о выполненных работах
    EXPENSE = "expense"  # перечень расходов
    EVIDENCE = "evidence"  # подтверждающие материалы, в том числе скриншоты
    OTHER = "other"  # файл, который не относится к ролям выше


class Relation(StrEnum):
    """Как match связал работы из разных документов.

    Значение same_work само по себе ошибкой не является.
    Ошибкой становятся остальные значения и список field_mismatches.
    """

    SAME_WORK = "same_work"  # одна и та же работа в разных документах
    MISSING_IN_REPORT = "missing_in_report"  # работа есть во входных документах и отсутствует в отчете
    EXTRA_IN_REPORT = "extra_in_report"  # работа есть в отчете и не найдена во входных документах
    UNCERTAIN = "uncertain"  # сопоставление неуверенное и уходит на ручную проверку


class FindingType(StrEnum):
    """Вид замечания.

    Функция имеет право вернуть только типы из своего набора внизу файла.
    """

    MISSING_IN_REPORT = "missing_in_report"  # требование не отражено в отчете
    EXTRA_IN_REPORT = "extra_in_report"  # в отчете есть работа, которой не было в исходных документах
    ID_MISMATCH = "id_mismatch"  # у одной работы разные номера задачи, заявки или договора
    TITLE_MISMATCH = "title_mismatch"  # у одной работы разные названия. Перефраз согласованного названия сюда не входит
    DEADLINE_MISMATCH = "deadline_mismatch"  # у одной работы разные сроки
    LABOR_MISMATCH = "labor_mismatch"  # часы калькуляции не сходятся с текстом отчета. Считает calc
    CATEGORY_MISMATCH = "category_mismatch"  # у одной работы разные категории
    SEMANTIC_MISMATCH = "semantic_mismatch"  # постановка и результат расходятся по смыслу
    COST_NOT_HOURS_TIMES_RATE = "cost_not_hours_times_rate"  # стоимость строки не равна часам, умноженным на ставку
    TOTAL_MISMATCH = "total_mismatch"  # заявленный итог не равен сумме строк
    DUPLICATE_ITEM = "duplicate_item"  # одна и та же позиция повторяется
    NUMERIC_ANOMALY = "numeric_anomaly"  # отрицательное число или нулевая ставка при ненулевой стоимости. Более точный тип важнее
    IMAGE_DUPLICATE = "image_duplicate"  # два изображения комплекта совпадают
    EXPENSE_WITHOUT_PROOF = "expense_without_proof"  # строка расхода без подтверждающего файла. Возвращает check
    EXPENSE_NAME_MISMATCH = "expense_name_mismatch"  # название расхода не совпало с калькуляцией. Возвращает check
    EXTRA_EXPENSE = "extra_expense"  # строка расхода, которой нет в калькуляции. Возвращает check


class Severity(StrEnum):
    """Критичность замечания для приемки отчета."""

    HIGH = "high"  # ошибка в деньгах или отсутствие работы
    MEDIUM = "medium"  # расхождение поля, которое сумму не ломает
    LOW = "low"  # замечание для сведения, без обязательной правки


class FieldMismatch(StrEnum):
    """Расхождение конкретного поля у пары, которую match уже счел одной работой.

    Список заполняется только при relation same_work. У остальных связей он пустой.
    """

    ID = "id_mismatch"  # разные номера задачи, заявки или договора
    TITLE = "title_mismatch"  # разные названия
    DEADLINE = "deadline_mismatch"  # разные сроки
    CATEGORY = "category_mismatch"  # разные категории


class Page(TypedDict):
    """Одна страница документа после чтения файла."""

    page: int
    """Номер страницы, начиная с 1. У файла без разбиения на страницы равен 1."""

    text: str
    """Извлеченный текст страницы. У изображения без распознавания пустая строка."""


class Document(TypedDict):
    """Файл комплекта после ingest, уже разложенный на страницы."""

    document_id: str
    """Идентификатор документа внутри пакета. Его проставляют WorkItem и Evidence."""

    role: DocumentRole
    """Роль файла. Слои читают только документы нужной роли."""

    path: str
    """Путь к исходному файлу. Путь должен открываться. Абсолютный путь допустим."""

    pages: list[Page]
    """Страницы в порядке чтения. Ключ обязателен и тогда, когда список пуст."""


class Package(TypedDict):
    """Комплект документов одного подрядчика. Это выход ingest и вход extract и vision."""

    package_id: str
    """Идентификатор комплекта. Совпадает с package_id манифеста."""

    documents: list[Document]
    """Все файлы комплекта. Порядок совпадает с порядком в манифесте."""


class ManifestDocument(TypedDict):
    """Одна запись manifest.json до чтения файла. Страниц здесь еще нет."""

    document_id: str
    """Идентификатор, который ingest переносит в Document без изменения."""

    role: DocumentRole
    """Роль файла, заданная человеком в манифесте, а не угаданная по имени."""

    path: str
    """Путь к файлу относительно каталога пакета или абсолютный путь."""


class Manifest(TypedDict):
    """Описание комплекта на диске. Ingest читает его и не придумывает состав пакета сам."""

    package_id: str
    """Идентификатор комплекта. Попадает в Package.package_id."""

    documents: list[ManifestDocument]
    """Файлы, которые ingest обязан прочитать. Лишние файлы каталога в пакет не входят."""


class WorkItem(TypedDict):
    """Одна строка, извлеченная из документа: работа или строка итога.

    Все ключи обязательны. Если значение не найдено, пишется None, а не пропуск ключа.
    Это выход extract и вход match и calc.
    """

    item_id: str
    """Идентификатор строки. На него ссылается Alignment.item_ids."""

    document_id: str
    """Документ, из которого взята строка."""

    page: int
    """Страница цитаты."""

    quote: str
    """Дословный фрагмент, по которому строка извлечена."""

    task_number: str | None
    """Идентификатор строки, как в тексте: номер задачи, заявки или договора. None, если идентификатора нет."""

    title: str | None
    """Название работы. None, если из текста оно не извлечено."""

    category: str | None
    """Категория работы. None, если категории нет."""

    deadline: str | None
    """Срок в той записи, в какой он стоит в документе. None, если срока нет."""

    labor_hours: int | float | None
    """Трудоемкость в часах. None, если в строке часов нет."""

    hourly_rate: int | float | None
    """Ставка в рублях за час. None, если ставки нет."""

    cost: int | float | None
    """Стоимость строки в рублях. None, если у строки нет своей стоимости."""

    result_requirements: str | None
    """Что требовалось сделать. Обычно приходит из постановки. None, если такого текста нет."""

    completed_work: str | None
    """Что сделано по тексту отчета. None, если отчет этого не говорит."""

    is_total: bool
    """True у строки "Итого". У обычной работы False. Ключ опускать нельзя."""

    confidence: float
    """Уверенность извлечения от 0 до 1. Правило без модели ставит высокое значение."""


class Evidence(TypedDict):
    """Место в документе, на которое опирается замечание. Человек должен найти цитату в файле."""

    document_id: str
    """Документ цитаты."""

    page: int
    """Страница цитаты."""

    quote: str
    """Дословный фрагмент. Не пересказ и не сгенерированное объяснение."""

class ImageEvidence(TypedDict):
    """Ссылка на изображение, извлечённое из файла комплекта."""

    document_id: str
    page: int
    image_index: int

class ExpenseScope(TypedDict):
    """Полная калькуляция для расходов одного договора и периода"""

    expense_document_id: str
    calculation_item_ids: list[str]


class ExpenseProof(TypedDict):
    """Проверенные подтверждения строки, пустой список означает их отсутствие"""

    expense_item_id: str
    evidence: list[Evidence]


class TotalPair(TypedDict):
    """Итоги с одинаковым смыслом, периодом и составом работ"""

    expected_item_id: str
    actual_item_id: str


class CalcContext(TypedDict):
    """Неизвестные связи не включаются в списки и не считаются ошибками"""

    expense_scopes: list[ExpenseScope]
    expense_proofs: list[ExpenseProof]
    total_pairs: list[TotalPair]


class Alignment(TypedDict):
    """Связь работ, найденная match. Это еще не замечание.

    Замечание из связи собирает pipeline. Match список Finding не возвращает.
    """

    alignment_id: str
    """Идентификатор связи."""

    relation: Relation
    """Тип связи. Ровно одно значение из Relation."""

    item_ids: list[str]
    """Идентификаторы WorkItem, которые вошли в связь. У пропуска и лишней работы здесь одна сторона."""

    score: float
    """Уверенность сопоставления от 0 до 1. Ниже 0.75 связь уходит на ручную проверку."""

    note: str
    """Короткое пояснение, почему связь такая. Пустая строка допустима, отсутствие ключа нет."""

    field_mismatches: list[FieldMismatch]
    """Расхождения полей при relation same_work. Для остальных связей список пустой."""


class Finding(TypedDict):
    """Одно замечание аудитора. Все ключи обязательны.

    Сравнение в eval идет по type, expected и actual. finding_id на совпадение не влияет.
    """

    finding_id: str
    """Идентификатор замечания внутри прогона."""

    type: FindingType
    """Вид замечания. Слой ставит только тип из своего набора."""

    severity: Severity
    """Критичность. Денежная ошибка получает high, срок и категория получают medium."""

    confidence: float
    """Уверенность от 0 до 1. У проверки правилом это 0.95."""

    summary: str
    """Одна фраза о том, что не так. Ее читает человек в отчете."""

    manual_review: bool
    """True, если человек должен подтвердить замечание: низкий score или relation uncertain."""

    recommendation: str | None
    """Что исправить. None, если слой рекомендации не дает."""

    expected: str | None
    """Каким должно быть значение, строкой. None, если сравнивать не с чем."""

    actual: str | None
    """Каким значение оказалось, строкой. None, если фактического значения нет."""

    evidence: list[Evidence | ImageEvidence]
    """Цитаты и места в документах. В списке хотя бы одна цитата."""


class EvalSummary(TypedDict):
    """Сводка сравнения ответа модуля с эталонными замечаниями. Три целых числа."""

    found: int
    """Сколько эталонных замечаний нашлось в ответе."""

    missed: int
    """Сколько эталонных замечаний в ответе нет."""

    unexpected: int
    """Сколько замечаний ответа нет среди эталонных."""


class RunResult(TypedDict):
    """Все, что pipeline.run собрал по одному комплекту. Поля идут в порядке слоев."""

    package: Package
    """Результат ingest."""

    work_items: list[WorkItem]
    """Результат extract."""

    alignments: list[Alignment]
    """Результат match."""

    findings: list[Finding]
    """Замечания calc, vision и те, что пайплайн собрал из alignments."""


# check возвращает только эти типы. Другой FindingType из calc является ошибкой контракта.
CALC_FINDING_TYPES: frozenset[FindingType] = frozenset(
    {
        FindingType.COST_NOT_HOURS_TIMES_RATE,
        FindingType.TOTAL_MISMATCH,
        FindingType.DUPLICATE_ITEM,
        FindingType.NUMERIC_ANOMALY,
        FindingType.LABOR_MISMATCH,
        FindingType.EXPENSE_WITHOUT_PROOF,
        FindingType.EXPENSE_NAME_MISMATCH,
        FindingType.EXTRA_EXPENSE,
    }
)
# check_images возвращает только дубликаты изображений.
VISION_FINDING_TYPES: frozenset[FindingType] = frozenset({FindingType.IMAGE_DUPLICATE})
# Эти типы появляются из Alignment. Их собирает pipeline, не match и не calc.
ALIGNMENT_FINDING_TYPES: frozenset[FindingType] = frozenset(
    {
        FindingType.MISSING_IN_REPORT,
        FindingType.EXTRA_IN_REPORT,
        FindingType.SEMANTIC_MISMATCH,
        FindingType.ID_MISMATCH,
        FindingType.TITLE_MISMATCH,
        FindingType.DEADLINE_MISMATCH,
        FindingType.CATEGORY_MISMATCH,
    }
)

SourceDir = Path
"""Каталог комплекта. Вход ingest и pipeline.run."""

ManifestPath = Path | None
"""Путь к manifest.json. None значит файл manifest.json в каталоге комплекта."""

ReportPath = Path
"""Путь к файлу отчета, который пишет слой report."""
