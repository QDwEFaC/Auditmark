"""
 подход гоняет рабочий match с моделью из реестра sch/embeddings.json
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from match import EMBEDDINGS_FLAG, _Meaning, embedding_model, match

MODEL = embedding_model()["name"]


def similarity(left: dict, right: dict) -> float:
    titles = (left["title"] or left["quote"] or "", right["title"] or right["quote"] or "")
    return _Meaning(list(titles))(titles[0], titles[1])


def run(items: list[dict], limits: dict) -> list[dict]:
    os.environ[EMBEDDINGS_FLAG] = "1"
    return match(items)
