"""Запуск одного подхода сопоставления.

Из корня проекта:

    uv run python -m experiments.match texts
"""

from __future__ import annotations

import sys

from experiments.match import bge, bge_mec, e5, frida, registry, texts
from experiments.match.common import execute

APPROACHES = {
    "bge": bge,
    "bge_mec": bge_mec,
    "texts": texts,
    "e5": e5,
    "frida": frida,
    "registry": registry,
}


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in APPROACHES:
        known = ", ".join(APPROACHES)
        print(f"Укажи подход: {known}")
        sys.exit(2)
    execute(name, APPROACHES[name])


if __name__ == "__main__":
    main()
