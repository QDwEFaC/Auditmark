"""Плагины отбора вершин для Morpheus, сопоставления и анализа.

Файл в этом каталоге или в каталоге из MORPHISM_FILTERS задает фильтр:
id, name и функцию keep(vertex). Вершина участвует, если ее принимает
хотя бы один отмеченный фильтр. Раздел остается, когда под ним есть
принятая вершина. Функция sample(roots), если она есть, сама называет
id вершин и тогда keep для этого фильтра не вызывается.
"""

from __future__ import annotations

import importlib.util
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from experiments.morphism.outline import Block

Keep = Callable[[dict], bool]
Sample = Callable[[list[tuple[bool, Block]]], set[int]]


@dataclass(frozen=True)
class Filter:
    id: str
    name: str
    order: int
    on: bool
    note: str
    keep: Keep
    sample: Sample | None = None


def _module(path: Path):
    spec = importlib.util.spec_from_file_location(f"morphism_filter_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"не читается фильтр {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _filter(path: Path) -> Filter:
    module = _module(path)
    filter_id = getattr(module, "id", None)
    name = getattr(module, "name", None)
    keep = getattr(module, "keep", None)
    order = getattr(module, "order", 100)
    on = getattr(module, "on", True)
    note = getattr(module, "note", "")
    if not isinstance(filter_id, str) or not filter_id.strip():
        raise ValueError(f"в {path.name} нет id")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"в {path.name} нет названия")
    if not callable(keep):
        raise ValueError(f"в {path.name} нет функции keep")
    if isinstance(order, bool) or not isinstance(order, int):
        raise ValueError(f"в {path.name} порядок должен быть целым")
    if not isinstance(on, bool):
        raise ValueError(f"в {path.name} признак включения должен быть да или нет")
    if not isinstance(note, str):
        raise ValueError(f"в {path.name} пояснение должно быть строкой")
    sample = getattr(module, "sample", None)
    if sample is not None and not callable(sample):
        raise ValueError(f"в {path.name} sample должна быть функцией")
    return Filter(
        filter_id.strip(),
        name.strip(),
        order,
        on,
        note.strip(),
        keep,
        sample if callable(sample) else None,
    )


def _directories() -> list[Path]:
    folders = [Path(__file__).resolve().parent]
    extra = os.environ.get("MORPHISM_FILTERS", "").strip()
    if not extra:
        return folders
    path = Path(extra).expanduser()
    if not path.is_dir():
        raise ValueError(f"каталог фильтров не найден: {path}")
    folders.append(path)
    return folders


def discover() -> list[Filter]:
    found: dict[str, Filter] = {}
    for directory in _directories():
        for file in sorted(directory.glob("*.py")):
            if file.name.startswith("_"):
                continue
            item = _filter(file)
            if item.id in found:
                raise ValueError(f"фильтр {item.id} объявлен дважды")
            found[item.id] = item
    return sorted(found.values(), key=lambda item: (item.order, item.name))


_cached: list[Filter] | None = None


def registry() -> list[Filter]:
    global _cached
    if _cached is None:
        _cached = discover()
    return _cached


def by_id() -> dict[str, Filter]:
    return {item.id: item for item in registry()}


def catalog() -> list[dict]:
    return [
        {"id": item.id, "name": item.name, "on": item.on, "note": item.note}
        for item in registry()
    ]


def resolve(raw: object) -> list[Filter]:
    known = by_id()
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, (list, tuple, set, frozenset)) and all(isinstance(item, str) for item in raw):
        items = [item.strip() for item in raw if item.strip()]
    else:
        raise ValueError("нужен список фильтров")
    missing = [item for item in items if item not in known]
    if missing:
        raise ValueError("нет такого фильтра")
    chosen: list[str] = []
    for item in items:
        if item not in chosen:
            chosen.append(item)
    return [known[item] for item in chosen]


def _vertex(block: Block, duty, anchor: bool) -> dict:
    return {
        "kind": block.kind,
        "sign": duty.sign,
        "role": duty.role,
        "point": block.point or "",
        "name": block.name or "",
        "body": block.body or "",
        "page": block.page,
        "anchor": anchor,
    }


def kept(marked: dict, roots: list[tuple[bool, Block]], chosen: list[Filter]) -> set[int]:
    """Принятые фильтром вершины и разделы на пути к ним. Корень файла остается."""
    show: set[int] = set()
    picked: set[int] = set()
    plain: list[Filter] = []
    for item in chosen:
        if item.sample is None:
            plain.append(item)
            continue
        picked.update(item.sample(roots))

    def walk(block: Block, anchor: bool) -> bool:
        child_hit = False
        for child in block.children:
            if walk(child, anchor):
                child_hit = True
        vertex = _vertex(block, marked[id(block)], anchor)
        own = id(block) in picked or any(item.keep(vertex) for item in plain)
        stay = own or block.kind == "doc" or child_hit
        if stay:
            show.add(id(block))
        return stay

    for anchor, root in roots:
        walk(root, anchor)
    return show
