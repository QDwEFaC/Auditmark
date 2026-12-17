"""Плагины связей между листьями.

Файл в этом каталоге или в каталоге из MORPHISM_PLUGINS задает алгоритм:
id, name и функцию links(left, right). Слева листья договора и дополнения,
справа подтверждающие документы. links возвращает пары
{source, target, strength} со силой от 0 до 1. Порог и веса применяет ядро.
"""

from __future__ import annotations

import contextvars
import importlib.util
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_agent: contextvars.ContextVar[dict | None] = contextvars.ContextVar("morphism_agent", default=None)
_alive: contextvars.ContextVar[Callable[[], bool] | None] = contextvars.ContextVar("morphism_alive", default=None)


def configure_agent(agent: dict | None) -> None:
    _agent.set(agent)


def current_agent() -> dict | None:
    return _agent.get()


def configure_alive(check: Callable[[], bool] | None) -> None:
    _alive.set(check)


def still_listening() -> bool:
    check = _alive.get()
    if check is None:
        return True
    try:
        return bool(check())
    except Exception:
        return True

Links = Callable[[list[dict], list[dict]], list[dict]]


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    order: int
    links: Links


def _module(path: Path):
    spec = importlib.util.spec_from_file_location(f"morphism_plugin_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"не читается плагин {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _plugin(path: Path) -> Plugin:
    module = _module(path)
    plugin_id = getattr(module, "id", None)
    name = getattr(module, "name", None)
    links = getattr(module, "links", None)
    order = getattr(module, "order", 100)
    if not isinstance(plugin_id, str) or not plugin_id.strip():
        raise ValueError(f"в {path.name} нет id")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"в {path.name} нет названия")
    if not callable(links):
        raise ValueError(f"в {path.name} нет функции links")
    if isinstance(order, bool) or not isinstance(order, int):
        raise ValueError(f"в {path.name} порядок должен быть целым")
    return Plugin(plugin_id.strip(), name.strip(), order, links)


def _directories() -> list[Path]:
    folders = [Path(__file__).resolve().parent]
    extra = os.environ.get("MORPHISM_PLUGINS", "").strip()
    if not extra:
        return folders
    path = Path(extra).expanduser()
    if not path.is_dir():
        raise ValueError(f"каталог плагинов не найден: {path}")
    folders.append(path)
    return folders


def discover() -> list[Plugin]:
    found: dict[str, Plugin] = {}
    for directory in _directories():
        for file in sorted(directory.glob("*.py")):
            if file.name.startswith("_"):
                continue
            plugin = _plugin(file)
            if plugin.id in found:
                raise ValueError(f"плагин {plugin.id} объявлен дважды")
            found[plugin.id] = plugin
    return sorted(found.values(), key=lambda item: (item.order, item.name))


_cached: list[Plugin] | None = None


def registry() -> list[Plugin]:
    global _cached
    if _cached is None:
        _cached = discover()
    return _cached


def by_id() -> dict[str, Plugin]:
    return {item.id: item for item in registry()}
