"""Плагины анализа уже связанных пунктов.

Файл в этом каталоге или в каталоге из MORPHISM_CHECKS задает проверку:
id, name и функцию findings(origin, other). На вход приходит пара листов,
на выход - список замечаний. Отчет вызывает только отмеченные проверки.
"""

from __future__ import annotations

import importlib.util
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

Findings = Callable[[dict, dict], list[dict]]


@dataclass(frozen=True)
class Check:
    id: str
    name: str
    order: int
    findings: Findings


def _module(path: Path):
    spec = importlib.util.spec_from_file_location(f"morphism_check_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"не читается проверка {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _check(path: Path) -> Check:
    module = _module(path)
    check_id = getattr(module, "id", None)
    name = getattr(module, "name", None)
    findings = getattr(module, "findings", None)
    order = getattr(module, "order", 100)
    if not isinstance(check_id, str) or not check_id.strip():
        raise ValueError(f"в {path.name} нет id")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"в {path.name} нет названия")
    if not callable(findings):
        raise ValueError(f"в {path.name} нет функции findings")
    if isinstance(order, bool) or not isinstance(order, int):
        raise ValueError(f"в {path.name} порядок должен быть целым")
    return Check(check_id.strip(), name.strip(), order, findings)


def _directories() -> list[Path]:
    folders = [Path(__file__).resolve().parent]
    extra = os.environ.get("MORPHISM_CHECKS", "").strip()
    if not extra:
        return folders
    path = Path(extra).expanduser()
    if not path.is_dir():
        raise ValueError(f"каталог проверок не найден: {path}")
    folders.append(path)
    return folders


def discover() -> list[Check]:
    found: dict[str, Check] = {}
    for directory in _directories():
        for file in sorted(directory.glob("*.py")):
            if file.name.startswith("_"):
                continue
            check = _check(file)
            if check.id in found:
                raise ValueError(f"проверка {check.id} объявлена дважды")
            found[check.id] = check
    return sorted(found.values(), key=lambda item: (item.order, item.name))


_cached: list[Check] | None = None


def registry() -> list[Check]:
    global _cached
    if _cached is None:
        _cached = discover()
    return _cached


def by_id() -> dict[str, Check]:
    return {item.id: item for item in registry()}


def catalog() -> list[dict[str, str]]:
    return [{"id": item.id, "name": item.name} for item in registry()]
