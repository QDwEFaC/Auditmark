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

## BGE-reranker

`BAAI/bge-reranker-v2-m3` оценивает близость текстов (`text_score`). Итоговый балл (`score`) учитывает номер работы, перефразирование, отмену и перенос. При общем номере от 0.75 ставится `same_work`, ниже нужна ручная проверка. Для остальных пар учитываются редкие общие слова. Лучшие свободные пары от 0.6 отправляются на проверку. Пороги заданы в `sch/thresholds.json`.

Запуск из корня проекта в отдельном окружении на Python 3.12

```bash
uv venv .venv-bge --python 3.12
uv pip install --python .venv-bge/bin/python -r experiments/match/bge/requirements.txt
.venv-bge/bin/python -m experiments.match bge
.venv-bge/bin/python -m experiments.match.check_mec
```

Поле `command` в JSON содержит шаблон общего запуска, для BGE установите пакеты из `experiments/match/bge/requirements.txt` и используйте Python из `.venv-bge`, как показано выше.

Первый запуск скачивает модель. Устройства проверяются по порядку от CUDA к Metal и затем CPU. Для повторения прогона с локальными весами укажите каталог модели и отключите загрузку из сети.

```bash
BGE_MODEL_PATH=.models/bge-reranker-v2-m3 HF_HUB_OFFLINE=1 .venv-bge/bin/python -m experiments.match bge
```

Прогон 16.12.2026 без дообучения

- Общий набор 91/100. Совпадения 61/61, спорные пары 13/21, пропуски 11/11, лишние работы 6/7.
- Синтетические сценарии МЭЦ 9/10. Отсутствие счета вызвало сомнение в проведенной консультации.
- Контрольные пары при одинаковом номере 111/140. В 16 из 50 случаев модель с правилами связала разные работы с похожими названиями.

Правила подбирались на этих примерах. Общий тест не штрафует за дополнительные связи. Нужна независимая проверка на новых документах.
