# Пробы сопоставления

Здесь сравниваются способы связать работы из `sch/examples/match_pairs.json`. Рабочая функция `src/match` эти файлы не вызывает. Обычный `uv run pytest` сюда не заходит.

Готовый пример без модели сравнивает тексты по основам слов: одинаковый номер дает `same_work`, общие основы при разных номерах дают `uncertain`.

```bash
uv run python -m experiments.match texts
```

Второй пример считает близость формулировок моделью `intfloat/multilingual-e5-small` на видеокарте CUDA. Пакет в проект не входит и ставится только на этот запуск:

```bash
uv run --with sentence-transformers python -m experiments.match e5
```

Запись появляется в `tests/models/runs/`. В ней дата, имя подхода, по каждой паре ожидаемая связь и полученная, `score` и близость формулировок.

Подход `registry` запускает рабочий `src/match` с включенной моделью из `sch/embeddings.json`:

```bash
uv run python -m experiments.match registry
```

## Своя модель

В реестре у каждой модели своя шкала баллов и, если модели нужен префикс перед текстом, поле `prefix`. Другая модель выбирается переменной окружения:

```bash
AUDITMARK_EMBEDDING_MODEL=deepvk/USER-bge-m3 uv run python -m experiments.match registry
```

Модели нет в реестре: `match` остановится и перечислит известные. Чтобы добавить новую, подбери ей шкалу:

```bash
uv run python -m experiments.match.calibrate intfloat/multilingual-e5-base --prefix "query: "
```

Команда печатает строку для `sch/embeddings.json` и три проверки: насколько одна работа и похожая другая работа отстоят от порога 0.75 в названиях, насколько постановка и результат отстоят от порога 0.5 в описаниях, сколько случаев эталона сошлось. Шкала подбирается так, чтобы медиана пар одной работы и медиана пар разных работ с похожими словами получили те же баллы, что у модели по умолчанию. Добавляй модель, если сошлись все 100 случаев. Тесты в `tests/models` проверят ее вместе с остальными: эталон, четыре ключевых случая и разделение классов на парах из `sch/examples/embedding_pairs.json`.

## Свой подход

Рядом с `texts.py` добавь файл со своим именем. В нем две функции и имя модели:

```python
MODEL = None  # или строка с именем модели

def similarity(left: dict, right: dict) -> float:
    ...

def run(items: list[dict], limits: dict) -> list[dict]:
    ...
```

`items` это список `WorkItem` из примера. `limits` это пороги из `sch/thresholds.json`. `run` возвращает список `Alignment`: `alignment_id`, `relation`, `item_ids`, `score`, `note`, `field_mismatches`. Часы не сравнивай. Строки с `is_total` и документ `expense` не связывай.

В `experiments/match/__main__.py` добавь файл в `APPROACHES` под коротким именем. Если подходу нужен пакет, которого нет в `pyproject.toml`, передай его флагом `--with`. Он не попадает в зависимости проекта:

```bash
uv run --with sentence-transformers python -m experiments.match <имя>
```

Повтор в тот же день заменяет файл `tests/models/runs/<дата>-<имя>.json`. Веса модели в git не клади: в запись попадает только имя модели и числа. `src/match` меняется отдельно, когда один подход уже сходится с примером.
