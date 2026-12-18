"""Morpheus: несколько деревьев в браузере.

Каждый PDF разбирается в свое дерево и кладется рядом с уже загруженными.
Ребра есть только внутри документа: родитель и потомок. Связей между файлами нет.
На рисунке вершины - круги без подписей. Текст пути до корня показывается слева.

Запуск:
    python -m experiments.morphism.board
"""

from __future__ import annotations

import json
import math
import re
import select
import socket
import tempfile
import threading
import webbrowser
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from experiments.morphism.outline import Block, outline_of

PALETTE = ("#7d9a78", "#c4b48a", "#6a9a90", "#c4a0a4", "#8aa0b0", "#b3b07a", "#8e9890")
HIDE = frozenset({"cell", "column", "columns"})
WEB = Path(__file__).resolve().parent / "board_web"
HOST = "127.0.0.1"
PORT = 8765
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".map": "application/json",
}


@dataclass
class Loaded:
    id: str
    path: Path
    name: str
    root: Block
    pages: int
    clauses: int
    temporary: bool = False
    source: bool | None = None

    @property
    def is_source(self) -> bool:
        return _anchor(self.name) if self.source is None else self.source


def _title(block: Block) -> str:
    if block.kind == "doc":
        return Path(block.name).name
    if block.kind == "table":
        return "таблица"
    if block.kind == "image":
        return "рисунок"
    if block.kind == "columns":
        return "колонки"
    if block.kind == "column":
        return block.point or "колонка"
    if block.kind == "cell":
        return block.point or "ячейка"
    point = (block.point or "").strip()
    name = " ".join(block.name.split())
    if point and name and name != point:
        return f"{point}  {name}"
    return point or name or block.kind


def _page(value: int | None) -> int | None:
    if value is None:
        return None
    return int(value)


def _visible(block: Block, cells: bool) -> bool:
    return cells or block.kind not in HIDE


_DX = 90
_DY = 28
_GAP = 80
_WALL = 56
_ANGLE = math.radians(75)
# Глубина уходит к стене, порядок чтения - сверху вниз под 75 градусов к горизонту.
# Справа то же самое, отраженное по вертикали.
_DEPTH = {
    "left": (math.sin(_ANGLE), math.cos(_ANGLE)),
    "right": (-math.sin(_ANGLE), math.cos(_ANGLE)),
}
_ORDER = {
    "left": (math.cos(_ANGLE), math.sin(_ANGLE)),
    "right": (-math.cos(_ANGLE), math.sin(_ANGLE)),
}


def _anchor(name: str) -> bool:
    folded = name.casefold().replace("ё", "е")
    return "договор" in folded or "дополнен" in folded


def _forest(
    docs: list[Loaded],
    cells: bool,
    points: bool = False,
    filters: frozenset[str] | None = None,
) -> tuple[list[dict], list[dict], dict[str, dict]]:
    from experiments.morphism.duty import assign, shown_ids
    from experiments.morphism.filters import kept, resolve

    marked = assign([(doc.is_source, doc.root) for doc in docs])
    roots = [doc.root for doc in docs]
    if filters is not None:
        keep = kept(marked, [(doc.is_source, doc.root) for doc in docs], resolve(filters))
    elif points:
        keep = shown_ids(marked, roots)
    else:
        keep = None
    nodes: list[dict] = []
    links: list[dict] = []
    details: dict[str, dict] = {}
    sides: dict[str, list[list[dict]]] = {"left": [], "right": []}
    for doc_index, doc in enumerate(docs):
        color = PALETTE[doc_index % len(PALETTE)]
        cursor = [0.0]
        number = [0]
        local: list[tuple[dict, float]] = []

        def _shown(block: Block) -> bool:
            if filters is None and not _visible(block, cells):
                return False
            return keep is None or id(block) in keep

        def walk(block: Block, parent: str | None, depth: int, ancestors: tuple[str, ...]) -> tuple[float, float]:
            node_id = f"{doc_index}:{number[0]}"
            number[0] += 1
            title = _title(block)
            chain = ancestors + (title,)
            page = _page(block.page)
            duty = marked[id(block)]
            node = {
                "id": node_id,
                "doc": doc_index,
                "parent": parent,
                "depth": depth,
                "kind": block.kind,
                "color": color,
                "title": title,
                "page": page,
                "duty": duty.role,
                "x": 0.0,
                "y": 0.0,
            }
            nodes.append(node)
            details[node_id] = {
                "id": node_id,
                "title": title,
                "page": page,
                "kind": block.kind,
                "body": block.body or "",
                "path": list(chain),
                "duty": duty.role,
                "note": duty.note,
            }
            if parent is not None:
                links.append({"source": parent, "target": node_id})
            children = [child for child in block.children if _shown(child)]
            if not children:
                raw = cursor[0]
                cursor[0] += 1.0
                local.append((node, raw))
                return raw, raw
            spans = [walk(child, node_id, depth + 1, chain) for child in children]
            raw = (spans[0][0] + spans[-1][1]) / 2
            local.append((node, raw))
            return spans[0][0], spans[-1][1]

        walk(doc.root, None, 0, ())
        if not local:
            continue
        side = "left" if doc.is_source else "right"
        depth_hat = _DEPTH[side]
        order_hat = _ORDER[side]
        low = min(raw for _node, raw in local)
        high = max(raw for _node, raw in local)
        mid = (low + high) / 2
        group = [node for node, _raw in local]
        for node, raw in local:
            depth_x = node["depth"] * _DX
            spread = (raw - mid) * _DY
            node["x"] = depth_x * depth_hat[0] + spread * order_hat[0]
            node["y"] = depth_x * depth_hat[1] + spread * order_hat[1]
            node["side"] = side
        sides[side].append(group)
    for side, groups in sides.items():
        cursor = 0.0
        for group in groups:
            top = min(node["y"] for node in group)
            drop = cursor - top
            for node in group:
                node["y"] += drop
            cursor = max(node["y"] for node in group) + _GAP
        flat = [node for group in groups for node in group]
        if not flat:
            continue
        if side == "left":
            slide = -_WALL - max(node["x"] for node in flat)
        else:
            slide = _WALL - min(node["x"] for node in flat)
        for node in flat:
            node["x"] += slide
            if node["parent"] is None:
                node["fx"] = node["x"]
                node["fy"] = node["y"]
    _meet(sides)
    return nodes, links, details


def _span_center(groups: list[list[dict]]) -> float | None:
    flat = [node for group in groups for node in group]
    if not flat:
        return None
    low = min(node["y"] for node in flat)
    high = max(node["y"] for node in flat)
    return (low + high) / 2


def _meet(sides: dict[str, list[list[dict]]]) -> None:
    """Геометрические центры левой и правой сторон стоят на одной высоте."""
    left = _span_center(sides["left"])
    right = _span_center(sides["right"])
    if left is None or right is None:
        return
    shift = left - right
    for group in sides["right"]:
        for node in group:
            node["y"] += shift
            if "fy" in node:
                node["fy"] = node["y"]


def build_graph(
    docs: list[Loaded],
    cells: bool = False,
    points: bool = False,
    filters: frozenset[str] | None = None,
) -> dict[str, list]:
    """Один лес из нескольких деревьев. Компоненты не соединены."""
    nodes, links, _details = _forest(docs, cells, points, filters)
    return {
        "nodes": nodes,
        "links": links,
        "documents": [{"id": doc.id, "name": doc.name, "source": doc.is_source} for doc in docs],
        "wall": _WALL,
    }


class Library:
    def __init__(self) -> None:
        self.docs: list[Loaded] = []
        self.cells = False
        self.points = False
        self.filters: frozenset[str] | None = None
        self._seq = 1
        self._lock = threading.Lock()

    def add(self, path: Path, name: str, *, temporary: bool) -> Loaded:
        path = Path(path)
        try:
            root, pages, clauses = outline_of(path)
        except Exception:
            if temporary:
                path.unlink(missing_ok=True)
            raise
        root.name = Path(name).name or path.name
        with self._lock:
            doc = Loaded(f"d{self._seq}", path, root.name, root, pages, clauses, temporary)
            self._seq += 1
            self.docs.append(doc)
            return doc

    def set_source(self, doc_id: str, source: bool) -> None:
        with self._lock:
            for index, doc in enumerate(self.docs):
                if doc.id == doc_id:
                    self.docs[index] = replace(doc, source=source)
                    return
        raise BoardError("Документ не найден")

    def remove(self, doc_id: str) -> bool:
        with self._lock:
            for index, doc in enumerate(self.docs):
                if doc.id == doc_id:
                    removed = self.docs.pop(index)
                    break
            else:
                return False
        if removed.temporary:
            removed.path.unlink(missing_ok=True)
        return True

    def take(
        self,
        cells: bool | None = None,
        points: bool | None = None,
        filters: frozenset[str] | None = None,
        *,
        update_filters: bool = False,
    ) -> tuple[list[Loaded], bool, bool, frozenset[str] | None]:
        with self._lock:
            if cells is not None:
                self.cells = cells
            if points is not None:
                self.points = points
            if update_filters:
                self.filters = filters
            return list(self.docs), self.cells, self.points, self.filters

    def close(self) -> None:
        with self._lock:
            docs = list(self.docs)
            self.docs.clear()
        for doc in docs:
            if doc.temporary:
                doc.path.unlink(missing_ok=True)


library = Library()


class BoardError(Exception):
    pass


def _filename(header: str) -> str:
    star = re.search(r"filename\*\s*=\s*([^;\r\n]+)", header, re.IGNORECASE)
    if star:
        value = star.group(1).strip().strip('"')
        if "''" in value:
            value = value.split("''", 1)[1]
        name = unquote(value)
        if name:
            return Path(name).name or "upload.pdf"
    match = re.search(r'filename\s*=\s*"([^"]*)"', header, re.IGNORECASE)
    if match and match.group(1).strip():
        return Path(match.group(1).strip()).name or "upload.pdf"
    match = re.search(r"filename\s*=\s*([^;\r\n]+)", header, re.IGNORECASE)
    if match:
        name = match.group(1).strip().strip('"')
        if name:
            return Path(name).name
    return "upload.pdf"


def _file_part(content_type: str, body: bytes) -> tuple[str, bytes] | None:
    match = re.search(r'boundary="?([^";]+)"?', content_type, re.IGNORECASE)
    if not match:
        return None
    marker = b"--" + match.group(1).encode("utf-8")
    for raw in body.split(marker):
        chunk = raw
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        elif chunk.startswith(b"\n"):
            chunk = chunk[1:]
        if chunk.endswith(b"\r\n"):
            chunk = chunk[:-2]
        elif chunk.endswith(b"\n"):
            chunk = chunk[:-1]
        if not chunk or chunk == b"--":
            continue
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            head, sep, data = chunk.partition(b"\n\n")
        if not sep:
            continue
        header = head.decode("utf-8", "replace")
        if re.search(r'name="file"', header) is None and re.search(r"name='file'", header) is None:
            if re.search(r"(?:^|[;\s])name=file(?:$|[;\s])", header) is None:
                continue
        return _filename(header), data
    return None


def _write_temp(data: bytes) -> Path:
    handle = tempfile.NamedTemporaryFile(prefix="morphism-board-", suffix=".pdf", delete=False)
    try:
        handle.write(data)
    finally:
        handle.close()
    return Path(handle.name)


def _flag(query: dict[str, list[str]], name: str) -> bool:
    raw = query.get(name, ["0"])
    return bool(raw) and raw[-1] == "1"


def _media(header: str) -> str:
    return header.split(";", 1)[0].strip().lower()


def _read_body(handler: BaseHTTPRequestHandler) -> bytes:
    raw = handler.headers.get("Content-Length")
    if raw is None:
        raise BoardError("нет тела запроса")
    try:
        length = int(raw)
    except ValueError as exc:
        raise BoardError("нет тела запроса") from exc
    if length < 0:
        raise BoardError("нет тела запроса")
    return handler.rfile.read(length)


def _client_open(handler: BaseHTTPRequestHandler) -> bool:
    sock = handler.connection
    try:
        ready, _, _ = select.select([sock], [], [], 0)
    except (OSError, ValueError):
        return False
    if not ready:
        return True
    try:
        peeked = sock.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
    except BlockingIOError:
        return True
    except OSError:
        return False
    return peeked != b""


def _send(handler: BaseHTTPRequestHandler, status: int, data: bytes, content_type: str) -> None:
    try:
        handler.send_response(status)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError):
        handler.close_connection = True
        handler.log_message("клиент закрыл соединение")


def _json(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    _send(handler, status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")


def _chunk(handler: BaseHTTPRequestHandler, payload: dict) -> None:
    raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    block = f"{len(raw):X}\r\n".encode("ascii") + raw + b"\r\n"
    try:
        handler.wfile.write(block)
        handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError):
        handler.close_connection = True
        raise


def _open_stream(handler: BaseHTTPRequestHandler) -> None:
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Transfer-Encoding", "chunked")
        handler.end_headers()
    except (BrokenPipeError, ConnectionResetError):
        handler.close_connection = True
        raise


def _end_stream(handler: BaseHTTPRequestHandler) -> None:
    if handler.close_connection:
        return
    try:
        handler.wfile.write(b"0\r\n\r\n")
        handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError):
        handler.close_connection = True


def _stream_run(handler: BaseHTTPRequestHandler, run) -> None:
    _open_stream(handler)
    try:
        result = _while_open(handler, lambda: run(lambda payload: _chunk(handler, payload)))
        _chunk(handler, {"result": result})
    except (BoardError, ValueError) as exc:
        if not handler.close_connection:
            _chunk(handler, {"error": str(exc)})
    except (BrokenPipeError, ConnectionResetError):
        handler.close_connection = True
        handler.log_message("клиент закрыл соединение")
    finally:
        _end_stream(handler)


def _empty(handler: BaseHTTPRequestHandler, status: int) -> None:
    handler.send_response(status)
    handler.send_header("Content-Length", "0")
    handler.end_headers()


def _web_file(url_path: str) -> Path | None:
    rel = "index.html" if url_path == "/" else url_path.lstrip("/")
    if not rel or "\\" in rel:
        return None
    root = WEB.resolve()
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _static(handler: BaseHTTPRequestHandler, url_path: str) -> None:
    found = _web_file(url_path)
    if found is None:
        _send(handler, 404, b"not found", "text/plain; charset=utf-8")
        return
    _send(handler, 200, found.read_bytes(), TYPES.get(found.suffix.lower(), "application/octet-stream"))


def _filters_of(payload: dict) -> frozenset[str] | None:
    if "filters" not in payload:
        return None
    from experiments.morphism.filters import resolve

    try:
        return frozenset(item.id for item in resolve(payload.get("filters")))
    except ValueError as exc:
        raise BoardError(str(exc)) from exc


def _graph(handler: BaseHTTPRequestHandler, query: dict[str, list[str]]) -> None:
    cells = _flag(query, "cells")
    points = _flag(query, "points")
    if "filters" in query:
        try:
            from experiments.morphism.filters import resolve

            chosen = frozenset(item.id for item in resolve(query.get("filters", [""])[-1]))
        except ValueError as exc:
            _json(handler, 400, {"error": str(exc)})
            return
        docs, _cells, _points, chosen = library.take(cells, points, chosen, update_filters=True)
    else:
        docs, cells, points, chosen = library.take(cells, points)
    _json(handler, 200, build_graph(docs, cells, points, chosen))


def _node(handler: BaseHTTPRequestHandler, node_id: str) -> None:
    if not node_id or "/" in node_id:
        _json(handler, 404, {"error": "нет такого узла"})
        return
    docs, cells, points, chosen = library.take()
    _nodes, _links, details = _forest(docs, cells, points, chosen)
    found = details.get(node_id)
    if found is None:
        _json(handler, 404, {"error": "нет такого узла"})
        return
    _json(handler, 200, found)


def _add_path(raw: str) -> Loaded:
    if not raw.strip():
        raise BoardError("нужен путь к PDF")
    path = Path(raw).expanduser()
    if not path.is_file():
        raise BoardError("файл не найден")
    return library.add(path, path.name, temporary=False)


def _add_upload(content_type: str, body: bytes) -> Loaded:
    part = _file_part(content_type, body)
    if part is None or not part[1]:
        raise BoardError("нужен файл PDF")
    name, data = part
    path = _write_temp(data)
    return library.add(path, name, temporary=True)


def _doc_payload(doc: Loaded) -> dict:
    return {"id": doc.id, "name": doc.name, "pages": doc.pages, "clauses": doc.clauses}


def _weights_of(payload: dict) -> dict[str, float]:
    from experiments.morphism.board_match import parse_weights

    raw = payload.get("weights")
    if raw is None and isinstance(payload.get("id"), str) and payload.get("id"):
        raw = {payload["id"]: 1}
    try:
        return parse_weights(raw)
    except ValueError as exc:
        raise BoardError(str(exc)) from exc


def _agent_of(payload: dict) -> dict | None:
    raw = payload.get("agent")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise BoardError("нужен агент")
    url = raw.get("url", "")
    token = raw.get("token", "")
    model = raw.get("model", "")
    if not all(isinstance(item, str) for item in (url, token, model)):
        raise BoardError("нужен агент")
    return {"url": url.strip(), "token": token.strip(), "model": model.strip()}


def _threshold_of(payload: dict) -> float:
    from experiments.morphism.board_match import parse_threshold

    try:
        return parse_threshold(payload.get("threshold"))
    except ValueError as exc:
        raise BoardError(str(exc)) from exc


def _while_open(handler: BaseHTTPRequestHandler, run):
    from experiments.morphism.plugins import configure_alive

    configure_alive(lambda: _client_open(handler))
    try:
        return run()
    finally:
        configure_alive(None)


def _match(handler: BaseHTTPRequestHandler) -> None:
    from experiments.morphism.board_match import vote

    try:
        payload = _payload(handler)
        weights = _weights_of(payload)
        cells = bool(payload.get("cells"))
        points = bool(payload.get("points"))
        threshold = _threshold_of(payload)
        chosen = _filters_of(payload)
        agent = _agent_of(payload)
        docs, cells, points, chosen = library.take(cells, points, chosen, update_filters=chosen is not None)
    except BoardError as exc:
        _json(handler, 400, {"error": str(exc)})
        return

    def run(emit) -> dict:
        return vote(
            docs,
            cells,
            weights,
            points,
            threshold,
            chosen,
            agent,
            progress=lambda name: emit({"stage": "match", "id": name}),
        )

    _stream_run(handler, run)


def _report(handler: BaseHTTPRequestHandler) -> None:
    from experiments.morphism.board_report import review

    try:
        payload = _payload(handler)
        weights = _weights_of(payload)
        cells = bool(payload.get("cells"))
        points = bool(payload.get("points"))
        checks = payload.get("checks")
        if checks is not None and (
            not isinstance(checks, list) or not all(isinstance(item, str) for item in checks)
        ):
            raise BoardError("нужен список проверок")
        threshold = _threshold_of(payload)
        chosen = _filters_of(payload)
        agent = _agent_of(payload)
        docs, cells, points, chosen = library.take(cells, points, chosen, update_filters=chosen is not None)
    except BoardError as exc:
        _json(handler, 400, {"error": str(exc)})
        return

    def run(emit) -> dict:
        try:
            if agent:
                agent["_progress"] = emit
            return review(
                docs,
                cells,
                weights,
                checks,
                points,
                threshold,
                chosen,
                agent,
                progress=lambda name: emit({"stage": "match", "id": name}),
                on_check=lambda name: emit({"stage": "check", "id": name}),
            )
        except ValueError as exc:
            raise BoardError(str(exc)) from exc

    _stream_run(handler, run)


def _payload(handler: BaseHTTPRequestHandler) -> dict:
    body = _read_body(handler)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BoardError("не разобрать JSON") from exc
    if not isinstance(payload, dict):
        raise BoardError("не разобрать JSON")
    return payload


def _post(handler: BaseHTTPRequestHandler) -> None:
    parsed = urlparse(handler.path)
    if parsed.path == "/api/docs/source":
        try:
            data = _payload(handler)
            if not isinstance(data.get("source"), bool):
                raise BoardError("Укажите роль документа")
            library.set_source(data.get("id"), data["source"])
        except BoardError as exc:
            _json(handler, 400, {"error": str(exc)})
            return
        _empty(handler, 204)
        return
    if parsed.path == "/api/agent/models":
        from experiments.morphism.plugins.agent import list_models

        try:
            if _media(handler.headers.get("Content-Type", "")) != "application/json":
                raise BoardError("Ожидался JSON.")
            agent = _agent_of(_payload(handler))
            if not agent or not agent["url"]:
                raise BoardError("Укажите URL сервера.")
            models = list_models(agent["url"], agent["token"])
        except (BoardError, ValueError) as exc:
            _json(handler, 400, {"error": str(exc)})
            return
        _json(handler, 200, {"models": models})
        return
    if parsed.path == "/api/match":
        _match(handler)
        return
    if parsed.path == "/api/report":
        _report(handler)
        return
    if parsed.path != "/api/docs":
        _json(handler, 404, {"error": "не найдено"})
        return
    try:
        body = _read_body(handler)
        media = _media(handler.headers.get("Content-Type", ""))
        if media == "application/json":
            try:
                payload = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise BoardError("не разобрать JSON") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("path"), str):
                raise BoardError("нужен путь к PDF")
            doc = _add_path(payload["path"])
        elif media == "multipart/form-data":
            doc = _add_upload(handler.headers.get("Content-Type", ""), body)
        else:
            raise BoardError("ожидался JSON или файл")
    except BoardError as exc:
        _json(handler, 400, {"error": str(exc)})
        return
    except Exception as exc:
        _json(handler, 400, {"error": str(exc) or "не удалось прочитать PDF"})
        return
    _json(handler, 200, _doc_payload(doc))


def _delete(handler: BaseHTTPRequestHandler) -> None:
    parsed = urlparse(handler.path)
    prefix = "/api/docs/"
    if not parsed.path.startswith(prefix):
        _json(handler, 404, {"error": "не найдено"})
        return
    doc_id = unquote(parsed.path[len(prefix):])
    if not doc_id or "/" in doc_id:
        _json(handler, 404, {"error": "нет такого документа"})
        return
    if not library.remove(doc_id):
        _json(handler, 404, {"error": "нет такого документа"})
        return
    _empty(handler, 204)


def _get(handler: BaseHTTPRequestHandler) -> None:
    parsed = urlparse(handler.path)
    path = unquote(parsed.path)
    query = parse_qs(parsed.query)
    if path == "/api/algorithms":
        from experiments.morphism.board_match import algorithms

        _json(handler, 200, {"algorithms": algorithms(), "threshold": 0.75})
        return
    if path == "/api/checks":
        from experiments.morphism.checks import catalog

        _json(handler, 200, {"checks": catalog()})
        return
    if path == "/api/filters":
        from experiments.morphism.filters import catalog

        _json(handler, 200, {"filters": catalog()})
        return
    if path == "/api/graph":
        _graph(handler, query)
        return
    if path.startswith("/api/nodes/"):
        _node(handler, unquote(path[len("/api/nodes/"):]))
        return
    if path.startswith("/api/"):
        _json(handler, 404, {"error": "не найдено"})
        return
    if path == "/logo.jpg":
        logo = Path(__file__).resolve().parent / "logo.jpg"
        if logo.is_file():
            _send(handler, 200, logo.read_bytes(), "image/jpeg")
            return
    _static(handler, path)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        _get(self)

    def do_POST(self) -> None:
        _post(self)

    def do_DELETE(self) -> None:
        _delete(self)


def _bind() -> ThreadingHTTPServer:
    error: OSError | None = None
    for port in range(PORT, PORT + 100):
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
        except OSError as exc:
            error = exc
            continue
        server.daemon_threads = True
        return server
    raise SystemExit(f"нет свободного порта: {error}")


def main() -> None:
    server = _bind()
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(url, flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        library.close()


if __name__ == "__main__":
    main()
