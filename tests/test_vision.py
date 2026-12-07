"""Одинаковые и почти одинаковые изображения дают image_duplicate, чужое изображение нет."""

from contracts import Finding
from vision import check_images

from helpers import solid, validate, write_png


def test_exact_and_near_duplicates(tmp_path):
    red = solid((200, 30, 30))
    near = solid((200, 30, 30))
    near[0] = bytes((201, 30, 30)) + near[0][3:]
    blue = solid((30, 30, 200))
    write_png(tmp_path / "red-a.png", red)
    write_png(tmp_path / "red-b.png", red)
    write_png(tmp_path / "red-near.png", near)
    write_png(tmp_path / "blue.png", blue)

    package = {
        "package_id": "images",
        "documents": [
            {
                "document_id": document_id,
                "role": "evidence",
                "path": str(tmp_path / name),
            }
            for document_id, name in [
                ("red-a", "red-a.png"),
                ("red-b", "red-b.png"),
                ("red-near", "red-near.png"),
                ("blue", "blue.png"),
            ]
        ],
    }

    findings = check_images(package)

    duplicates = []
    for finding in findings:
        validate(finding, Finding)
        if finding["type"] == "image_duplicate":
            duplicates.append({piece["document_id"] for piece in finding["evidence"]})

    assert any({"red-a", "red-b"} <= group for group in duplicates)
    assert any({"red-a", "red-near"} <= group for group in duplicates)
    assert all("blue" not in group for group in duplicates)
