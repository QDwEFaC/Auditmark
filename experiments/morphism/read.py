"""Страницы комплекта: текстовый слой, а где его нет - OCR с привязкой к странице."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
from pypdf import PdfReader

from experiments.morphism.gold import PACKAGES

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT.parent / "32-mec" / "input" / "drive-download-20261130T084228Z-1-001"
OUT = ROOT / "out" / "morphism"
TOOLS = ROOT / "out" / "tools"
TESS = TOOLS / "usr" / "bin" / "tesseract"
TESSDATA = TOOLS / "usr" / "share" / "tesseract" / "tessdata"


@dataclass
class Page:
    document: str
    role: str
    number: int
    text: str
    source: str


@dataclass
class Doc:
    name: str
    role: str
    path: Path
    pages: list[Page] = field(default_factory=list)
    images: int = 0

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages)


@dataclass
class Bundle:
    id: str
    docs: list[Doc]
    contract: Doc
    addendum: Doc | None = None

    def by_role(self, role: str) -> Doc | None:
        return next((doc for doc in self.docs if doc.role == role), None)

    def text(self) -> str:
        parts = [self.contract.text]
        if self.addendum:
            parts.append(self.addendum.text)
        parts.extend(doc.text for doc in self.docs)
        return "\n".join(parts)


def role_of(name: str) -> str:
    low = name.lower()
    if "содержатель" in low:
        return "substantive"
    if "финансов" in low:
        return "finance"
    if low.startswith("акт") or "акт_" in low or "акт " in low:
        return "act"
    if "упд" in low or "счет-фактура" in low or "счёт-фактура" in low:
        return "upd"
    if "счет" in low or "счёт" in low:
        return "invoice"
    return "other"


def _needs_ocr(text: str) -> bool:
    body = re.sub(r"Оператор ЭДО.*", " ", text)
    body = re.sub(r"ДОКУМЕНТ ПОДПИСАН[\s\S]{0,180}", " ", body)
    letters = re.findall(r"[А-Яа-яA-Za-z]{4,}", body)
    return len(" ".join(letters)) < 80


def _ocr(pdf: Path, number: int, cache: Path) -> str:
    cache.parent.mkdir(parents=True, exist_ok=True)
    if cache.exists() and cache.stat().st_size > 0:
        return cache.read_text(encoding="utf-8")
    if not TESS.exists():
        return ""
    prefix = cache.with_suffix("")
    subprocess.run(
        ["pdftoppm", "-f", str(number), "-l", str(number), "-r", "300", "-png", str(pdf), str(prefix)],
        check=False,
        capture_output=True,
    )
    rendered = next(iter(sorted(prefix.parent.glob(prefix.name + "-*.png"))), None)
    if rendered is None:
        return ""
    proc = subprocess.run(
        [str(TESS), str(rendered), "stdout", "--tessdata-dir", str(TESSDATA), "-l", "rus", "--psm", "6"],
        check=False,
        capture_output=True,
        text=True,
    )
    text = proc.stdout or ""
    cache.write_text(text, encoding="utf-8")
    rendered.unlink(missing_ok=True)
    return text


def _load_doc(path: Path, role: str, bundle_id: str) -> Doc:
    doc = Doc(name=path.name, role=role, path=path)
    try:
        doc.images = sum(len(page.images) for page in PdfReader(str(path)).pages)
    except Exception:
        doc.images = 0
    pdf = pdfplumber.open(str(path))
    for index, page in enumerate(pdf.pages, 1):
        text = page.extract_text() or ""
        source = "text"
        # Короткий текстовый слой - это страница, а не скан. OCR только у страницы-картинки.
        if _needs_ocr(text) and page.images:
            cache = OUT / "ocr" / bundle_id / f"{re.sub(r'[^0-9A-Za-zа-яА-Я]+', '_', path.stem)}-{index}.txt"
            recognized = _ocr(path, index, cache)
            if len(recognized.strip()) > len(text.strip()):
                text = recognized
                source = "ocr"
        doc.pages.append(Page(path.name, role, index, text, source))
    pdf.close()
    return doc


def load(spec: dict) -> Bundle:
    if spec.get("root"):
        base = Path(spec["root"])
        folder = base
        contract_path = base / spec["contract"]
        addendum_path = base / spec["addendum"] if spec.get("addendum") else None
    else:
        folder = INPUT / spec["folder"]
        contract_path = INPUT / spec["contract"]
        addendum_path = INPUT / spec["addendum"] if spec.get("addendum") else None
    docs = []
    for path in sorted(folder.glob("*.pdf")):
        docs.append(_load_doc(path, role_of(path.name), spec["id"]))
    contract = _load_doc(contract_path, "contract", spec["id"])
    addendum = _load_doc(addendum_path, "addendum", spec["id"]) if addendum_path else None
    return Bundle(spec["id"], docs, contract, addendum)


def load_all() -> list[Bundle]:
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA.parent))
    return [load(spec) for spec in PACKAGES]
