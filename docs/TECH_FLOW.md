# Технический поток

Документ для разработчика. Он описывает один прогон комплекта: в каком порядке вызываются функции и какой тип лежит на каждом стыке. Смысл системы в целом описан в `SYSTEM_DESIGN.md`. Поля типов и пояснения к ним лежат в `src/contracts.py`. Этот документ их не повторяет: ниже только порядок вызовов и то, какой тип переходит через стык.

Слои друг друга не импортируют. Вызвать их по цепочке имеет право только `src/pipeline`. Пока функция не написана, она поднимает `NotImplementedError`.

В JSON перечисление записывается своей строкой: `Relation.SAME_WORK` на диске это `"same_work"`. Неизвестное значение поля пишется как `None`, ключ остается. Лишний ключ контракту не соответствует.

## Два входа

Боевой прогон собирает живой комплект и не пропускает тихо `NotImplementedError`.

```python
def run(
    source_dir: Path, out_dir: Path | None = None,
    calc_context: CalcContext | None = None,
) -> RunResult
```

Прогон примеров читает готовые JSON из `sch/examples/`, ловит `NotImplementedError` и помечает этап строкой `"stub"`. В список замечаний специалиста он ничего не пишет. Команда его не вызывает.

```python
def run_examples() -> dict
```

Запуск из корня проекта: `PYTHONPATH=src uv run python -m pipeline`. Команда вызывает `run` для каталога `sch/examples/package` и пишет отчет в `out`. Свои пути: `python -m pipeline каталог_комплекта каталог_отчета`. Если в каталоге комплекта есть `calc_context.json`, команда передает его третьим аргументом `run`.

## Боевой прогон

`run` выполняет вызовы строго в этом порядке. Результат предыдущего вызова становится входом следующего. Общий список замечаний складывается из трех частей и в этом же порядке попадает в `RunResult.findings`.

1. `ingest(source_dir: Path) -> Package`. Второй аргумент `run` в `ingest` не передает. Манифест всегда читается как `source_dir / "manifest.json"`. Прямой вызов `ingest(source_dir, manifest)` нужен тестам и точечной проверке: `manifest: Path | None`, `None` означает тот же файл в каталоге комплекта.
2. `extract(package: Package) -> list[WorkItem]`.
3. `match(work_items: list[WorkItem]) -> list[Alignment]`.
4. `check(work_items, alignments, package=package, context=calc_context) -> list[Finding]`. Эти замечания идут в общий список первыми.
5. `findings_from_alignments(work_items: list[WorkItem], alignments: list[Alignment]) -> list[Finding]`. Функция живет в `src/pipeline` и переводит связи в замечания. Они дописываются вторыми.
6. `check_images(package: Package) -> list[Finding]`. Они дописываются третьими.
7. Если `out_dir` задан, каталог создается и в него пишутся три файла. `compare` в этом пути не вызывается.

```python
write_json(findings: list[Finding], out_dir / "findings.json") -> None
write_csv(findings: list[Finding], out_dir / "findings.csv") -> None
write_html(findings_path: Path, out_dir / "findings.html") -> None
```

HTML читает уже записанный `findings.json`, а не список из памяти. После записи `run` возвращает `RunResult` с полями `package`, `work_items`, `alignments`, `findings`.

## ingest: каталог становится Package

Входной файл `manifest.json` имеет тип `Manifest`. Роль документа берется из него. Отсутствующий манифест или отсутствующий файл документа дает `FileNotFoundError`.

Выход `Package` повторяет `package_id` и порядок документов. У каждого документа появляются страницы. `path` в пакете должен открываться как файл. Текстовый файл становится страницами с текстом. У изображения без распознавания `text` пустая строка, а `page` начинается с 1. Слой не заполняет `WorkItem` и не создает `Finding`.

## extract: Package становится списком WorkItem

```python
def extract(package: Package) -> list[WorkItem]
```

Одна запись это одна строка работы или строка итога. Набор ключей типа `WorkItem` всегда полный. `item_id` дальше цитирует `Alignment.item_ids`. `is_total` равен `True` только у строки итога. Уверенность правила ориентируется на `rule_confidence` из `sch/thresholds.json`, сейчас 0.95.

Слой не возвращает `Alignment` и не возвращает `Finding`. Часы, ставку и стоимость он копирует из текста, а не вычисляет.

## match: список WorkItem становится списком Alignment

```python
def match(work_items: list[WorkItem]) -> list[Alignment]
```

`item_ids` содержит `WorkItem.item_id`. У `same_work` в списке обе стороны. У пропуска и лишней работы в списке сторона, которая есть. Связь со статусом одной работы требует оценку не ниже `match_same_work_min_score`, сейчас 0.75. Ниже этого порога пайплайн ставит `manual_review`. Ниже `manual_review_below`, сейчас 0.6, критичность замечания становится `low`.

`field_mismatches` заполняется только при `relation == same_work`. Для трех остальных значений `relation` список пустой. Расхождение часов в этот список не кладется: пара помечается `same_work`, а часы сравнивает `check` и возвращает `labor_mismatch`.

Функция возвращает связи. `Finding` из `match` не выходит.

## calc: работы и связи становятся Finding

```python
def check(
    work_items: list[WorkItem], alignments: list[Alignment],
    package: Package | None = None, context: CalcContext | None = None,
) -> list[Finding]
```

Возвращать можно только типы из `CALC_FINDING_TYPES`:

- `cost_not_hours_times_rate`, стоимость строки не равна часам, умноженным на ставку;
- `total_mismatch`, заявленный итог не равен сумме строк;
- `duplicate_item`, позиция повторяется;
- `numeric_anomaly`, отрицательное число или нулевая ставка при ненулевой стоимости, если более точный тип не подходит;
- `labor_mismatch`, часы калькуляции не сходятся с текстом отчета у пары `same_work`;
- `expense_without_proof`, строка расхода без файла;
- `expense_name_mismatch`, название расхода против калькуляции;
- `extra_expense`, строка расхода, которой в калькуляции нет.

Деньги сравниваются с допуском `money_abs_tolerance`, сейчас 1.0 рубль. 12 часов по 2000 дают 24000. Стоимость 24000.5 внутри допуска, 24002 уже нет. Уверенность правила равна `rule_confidence`, сейчас 0.95. Денежная ошибка получает `Severity.HIGH`.

Пороги читаются из `sch/thresholds.json`, а не зашиваются вторым смыслом в модуле. Числовые ожидания для примеров ТЗ лежат в `sch/examples/hours_rate_findings.json` и `sch/examples/total_findings.json`.

### Дополнительные данные для calc

Прежний вызов с двумя аргументами сохраняет арифметические проверки. Для расходов и сравнения итогов разных документов нужны `Package` и `CalcContext` из `src/contracts.py`. `WorkItem`, `Finding` и манифест не меняются.

`CalcContext` задается вызывающим кодом после извлечения строк. Для прототипа допустима ручная подготовка по исходным документам. Комментарии проверяющего служат эталоном оценки, в контекст их не подают.

- `expense_scopes`: документ расходов и полный список `calculation_item_ids`, разрешенных для этого договора и периода. Пустой список означает, что расходы не согласованы. Отсутствие записи означает, что сравнение пока невозможно. Строки калькуляции должны иметь роль `calculation`, расходы имеют роль `expense`.
- `expense_proofs`: `expense_item_id` и список подтверждений `evidence` с документом, страницей и цитатой. Подтверждение может находиться внутри самого PDF расходов. Пустой список означает проверенное отсутствие подтверждений. Если записи нет, связь неизвестна и замечание не создается. Проверяется наличие файлов, содержание цитат повторно не распознается.
- `total_pairs`: идентификаторы ожидаемого и фактического итога двух документов. Пары задаются только для одинакового периода, состава работ и смысла суммы. Плановые затраты и фактические расходы автоматически не приравниваются.

Сначала названия расходов сравниваются без учета регистра, пунктуации и повторных пробелов. Если название не совпало, одинаковый номер дает `expense_name_mismatch`, отсутствие номера среди разрешенных строк дает `extra_expense`. Оба замечания требуют ручной проверки, поскольку перефраз может обозначать ту же услугу. Неизвестное название не считается лишним расходом.

Один `document_id` должен описывать одну таблицу с одним смыслом стоимости. Несколько таблиц или плановые и фактические суммы одного PDF передаются как отдельные логические документы с тем же `path`. Иначе сумма всех строк PDF не имеет однозначного смысла. Принятая версия и версия с ошибками обрабатываются отдельно.

Неверные ссылки контекста дают `ValueError`, а не замечание о документах подрядчика. Автоматическая подготовка контекста и извлечение таблиц относятся к входным слоям. Сам `calc` PDF не читает.

Вызов из пайплайна: `run(source_dir, out_dir, calc_context=context)`. Для отдельной проверки: `check(items, alignments, package=package, context=context)`.

## Как Alignment становится Finding

`findings_from_alignments` обходит связи по порядку. Идентификатор строится из позиции в списке, начиная с 1. Если ни один `item_id` не найден среди работ, связь пропускается. Цитаты замечания собираются из найденных `WorkItem` в объекты `Evidence`.

`confidence` такого замечания равен `Alignment.score`. `summary` берется из `note`, а если строка пустая, из `title` или `quote` первой найденной работы. `recommendation`, `expected` и `actual` остаются `None`.

Дальше развилка по `relation`.

`same_work` сам по себе ничего не добавляет. Каждое значение `field_mismatches` добавляет отдельное замечание с `finding_id` вида `align-{n}-{mismatch}` и `type`, равным этой строке. Номер и название получают `high`, срок и категория получают `medium`. При `score < 0.6` критичность становится `low`. `manual_review` равен `True`, когда `score < 0.75`. Пороги берутся из `sch/thresholds.json`.

Остальные связи дают одно замечание с `finding_id` вида `align-{n}`:

| `Alignment.relation` | `Finding.type` | `severity` | `manual_review` |
| --- | --- | --- | --- |
| `missing_in_report` | `missing_in_report` | `high`, а при `score < 0.6` значение `low` | `score < 0.75` |
| `extra_in_report` | `extra_in_report` | `high`, а при `score < 0.6` значение `low` | `score < 0.75` |
| `uncertain` | `semantic_mismatch` | `low` | всегда `True` |

Эти семь типов собраны в `ALIGNMENT_FINDING_TYPES`. Другой тип эта функция не создает.

## vision: Package становится Finding

```python
def check_images(package: Package) -> list[Finding]
```

Единственный допустимый тип это `image_duplicate` из `VISION_FINDING_TYPES`. Вход тот же `Package`, что у `extract`: изображения лежат в документах роли `evidence` и в других файлах пакета, текст страницы для этой проверки не нужен. Замечание ссылается на файлы пары через `evidence`.

## report: список Finding становится файлами

`write_json` и `write_csv` принимают уже собранный список и путь. Они не фильтруют типы и не добавляют замечания. Повторное чтение JSON дает тот же список.

`write_html` принимает два пути. Первый указывает на JSON, который только что записал `write_json`. В HTML видны тип, объяснение, критичность, уверенность и цитата.

## eval: два списка Finding становятся EvalSummary

В `run` этой функции нет. Ее вызывают тесты и `run_examples`, когда `check` уже вернул список.

```python
def compare(expected: list[Finding], actual: list[Finding]) -> EvalSummary
```

Пара считается совпавшей по `(type, expected, actual)`. `finding_id` на совпадение не влияет. `found` считает эталонные записи, которые нашлись в ответе. `missed` считает эталонные, которых в ответе нет. `unexpected` считает ответ, которого нет среди эталонных.

## Что читает run_examples

Функция не открывает каталог комплекта. Она загружает `sch/examples/hours_rate_items.json` и `sch/examples/total_items.json` как `list[WorkItem]`, а `sch/examples/hours_rate_findings.json` как ожидаемый `list[Finding]`.

Дальше она вызывает четыре слоя и записывает состояние каждого:

- `extract` получает пустой `Package` `{"package_id": "brief", "documents": []}`;
- `match` получает список работ из примера часов;
- `check` получает оба списка работ и пустой `list[Alignment]`;
- `check_images` получает тот же пустой пакет;
- `compare` вызывается только если `check` вернул список, и сравнивает его с `hours_rate_findings.json`.

Ответ `run_examples` это словарь состояний `"ok"`, `"stub"` или `"skipped"`, плюс `eval_summary` или `None`. Это диагностика заглушек, а не `RunResult`.
