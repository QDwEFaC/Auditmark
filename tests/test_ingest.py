"""Прием комплекта читает manifest.json и возвращает пакет по контракту."""

import json
from pathlib import Path

import pytest

from contracts import Manifest, Package
from ingest import ingest

from helpers import ROOT, SCH, load_json, validate


def test_ingest_reads_manifest_and_puts_text_on_pages(tmp_path: Path):
    source = tmp_path / "pkg"
    source.mkdir()
    (source / "calculation.txt").write_text("12 часов, ставка 2000", encoding="utf-8")
    manifest = {
        "package_id": "pkg-1",
        "documents": [
            {
                "document_id": "calculation",
                "role": "calculation",
                "path": "calculation.txt",
            }
        ],
    }
    (source / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    validate(manifest, Manifest)

    package = ingest(source)

    validate(package, Package)
    assert package["package_id"] == "pkg-1"
    document = package["documents"][0]
    assert document["document_id"] == "calculation"
    assert document["role"] == "calculation"
    assert Path(document["path"]).is_file()
    text = "\n".join(page.get("text", "") for page in document["pages"])
    assert "12 часов, ставка 2000" in text


def test_ingest_uses_explicit_manifest_path(tmp_path: Path):
    source = tmp_path / "pkg"
    source.mkdir()
    (source / "spec.txt").write_text("Задача 3.2. Карта.", encoding="utf-8")
    manifest_path = tmp_path / "roles.json"
    manifest_path.write_text(
        json.dumps(
            {
                "package_id": "pkg-2",
                "documents": [
                    {
                        "document_id": "specification",
                        "role": "specification",
                        "path": "spec.txt",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    package = ingest(source, manifest_path)

    assert package["documents"][0]["role"] == "specification"
    assert package["documents"][0]["document_id"] == "specification"


def test_ingest_missing_file_raises(tmp_path: Path):
    source = tmp_path / "pkg"
    source.mkdir()
    (source / "manifest.json").write_text(
        json.dumps(
            {
                "package_id": "pkg-3",
                "documents": [
                    {
                        "document_id": "missing",
                        "role": "report",
                        "path": "no-such.txt",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(FileNotFoundError):
        ingest(source)


def test_ingest_reads_dogovor1_errors_manifest():
    manifest_path = SCH / "examples" / "dogovor1_errors_manifest.json"
    manifest = load_json(manifest_path)
    validate(manifest, Manifest)

    package = ingest(ROOT, manifest_path)

    validate(package, Package)
    assert package["package_id"] == manifest["package_id"]
    assert [item["document_id"] for item in package["documents"]] == [
        item["document_id"] for item in manifest["documents"]
    ]
    for expected, document in zip(manifest["documents"], package["documents"], strict=True):
        assert document["role"] == expected["role"]
        assert Path(document["path"]) == (ROOT / expected["path"]).resolve()
        assert Path(document["path"]).is_file()
        assert document["pages"][0]["page"] == 1
