"""Экран показа. Вызывает только pipeline.run и не повторяет проверки слоев."""

from __future__ import annotations

import json
import os
import re
import sys
import threading
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from contracts import DocumentRole
from pipeline import run

STATIC = Path(__file__).resolve().parent / "static"
RUNS = Path(os.environ.get("AUDITMARK_RUNS", "/tmp/auditmark-runs"))
_IMAGE_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
_SUFFIX = re.compile(r"\.[a-z0-9]{1,8}")

_lock = threading.Lock()
_runs: dict[str, dict] = {}

app = FastAPI(title="Auditmark")


def _roles(raw: str, count: int) -> list[str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=400, detail="Список ролей должен быть JSON.") from error
    if not isinstance(parsed, list) or len(parsed) != count:
        raise HTTPException(status_code=400, detail="Число ролей не совпадает с числом файлов.")
    allowed = {item.value for item in DocumentRole}
    for role in parsed:
        if role not in allowed:
            raise HTTPException(status_code=400, detail=f"Неизвестная роль: {role}.")
    return [str(role) for role in parsed]


def _safe_name(original: str, used: set[str]) -> str:
    stem = Path(original).stem
    cleaned = re.sub(r"[^0-9A-Za-zА-Яа-яЁё._-]+", "-", stem).strip(".-_")
    if not cleaned:
        cleaned = "file"
    suffix = Path(original).suffix.lower()
    if not _SUFFIX.fullmatch(suffix):
        suffix = ""
    candidate = cleaned
    number = 2
    while candidate in used:
        candidate = f"{cleaned}-{number}"
        number += 1
    used.add(candidate)
    return f"{candidate}{suffix}"


def _write_package(run_id: str, files: list[UploadFile], roles: list[str]) -> Path:
    source = RUNS / run_id / "source"
    source.mkdir(parents=True)
    used: set[str] = set()
    documents = []
    for upload, role in zip(files, roles, strict=True):
        filename = _safe_name(upload.filename or "file", used)
        target = source / filename
        target.write_bytes(upload.file.read())
        documents.append(
            {
                "document_id": Path(filename).stem,
                "role": role,
                "path": filename,
            }
        )
    manifest = {"package_id": run_id, "documents": documents}
    (source / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return source


def _execute(source: Path, out_dir: Path) -> tuple[dict, bool]:
    try:
        return run(source, out_dir, calc_context=None), True
    except NotImplementedError as error:
        name = str(error)
        if not name.startswith("report"):
            raise HTTPException(status_code=503, detail=f"Не готов этап {name}.") from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    try:
        return run(source, None, calc_context=None), False
    except NotImplementedError as error:
        raise HTTPException(status_code=503, detail=f"Не готов этап {error}.") from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _stored(run_id: str) -> dict:
    found = _runs.get(run_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Прогон не найден.")
    return found


def _document(stored: dict, document_id: str) -> dict:
    documents = stored["result"]["package"]["documents"]
    found = next((item for item in documents if item["document_id"] == document_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="Документ не найден.")
    path = Path(found["path"]).resolve()
    source = stored["source"].resolve()
    if path != source and source not in path.parents:
        raise HTTPException(status_code=404, detail="Документ не найден.")
    return found


@app.post("/api/runs")
def create_run(files: list[UploadFile] = File(...), roles: str = Form(...)) -> dict:
    if not files:
        raise HTTPException(status_code=400, detail="Нужен хотя бы один файл.")
    chosen = _roles(roles, len(files))
    if not _lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Проверка уже идет.")
    run_id = uuid4().hex
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        source = _write_package(run_id, files, chosen)
        out_dir = RUNS / run_id / "out"
        result, downloads_ready = _execute(source, out_dir)
    finally:
        _lock.release()
    stored = {
        "run_id": run_id,
        "source": source,
        "out_dir": out_dir,
        "result": result,
        "downloads_ready": downloads_ready,
    }
    _runs[run_id] = stored
    return _payload(stored)


@app.get("/api/runs/{run_id}")
def read_run(run_id: str) -> dict:
    return _payload(_stored(run_id))


@app.get("/api/runs/{run_id}/findings.json")
def read_json(run_id: str) -> FileResponse:
    return _download(run_id, "findings.json", "application/json")


@app.get("/api/runs/{run_id}/findings.csv")
def read_csv(run_id: str) -> FileResponse:
    return _download(run_id, "findings.csv", "text/csv")


@app.get("/api/runs/{run_id}/documents/{document_id}/images/{page}/{image_index}")
def read_image(run_id: str, document_id: str, page: int, image_index: int) -> Response:
    stored = _stored(run_id)
    document = _document(stored, document_id)
    path = Path(document["path"])
    if path.suffix.lower() in _IMAGE_SUFFIXES:
        if page != 1 or image_index != 1:
            raise HTTPException(status_code=404, detail="Изображение не найдено.")
        return FileResponse(path)
    if path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=404, detail="Изображение не найдено.")
    data = _pdf_image(path, page, image_index)
    return Response(content=data, media_type="image/png")


def _payload(stored: dict) -> dict:
    return {
        "run_id": stored["run_id"],
        "downloads_ready": stored["downloads_ready"],
        "result": stored["result"],
    }


def _download(run_id: str, name: str, media_type: str) -> FileResponse:
    stored = _stored(run_id)
    path = stored["out_dir"] / name
    if not path.is_file():
        raise HTTPException(status_code=409, detail="Запись файла еще не готова.")
    return FileResponse(path, media_type=media_type, filename=name)


def _pdf_image(path: Path, page: int, image_index: int) -> bytes:
    from pypdf import PdfReader

    try:
        reader = PdfReader(path)
        pdf_page = reader.pages[page - 1]
        image = pdf_page.images[image_index - 1].image
    except Exception as error:
        raise HTTPException(status_code=404, detail="Изображение не найдено.") from error
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
