"""Одинаковые и почти одинаковые изображения дают image_duplicate, чужое изображение нет."""
from PIL import Image

from contracts import Finding
from vision import check_images
from pypdf import PdfWriter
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

def test_finds_duplicate_and_near_duplicate_images_in_pdfs(tmp_path):
    documents = []

    for document_id, colors, change_pixel in [
        ("report-a", [(30, 30, 200), (200, 30, 30)], False),
        ("report-b", [(200, 30, 30)], False),
        ("report-near", [(200, 30, 30)], True),
        ("report-different", [(30, 200, 30)], False),
    ]:
        pages = [Image.new("RGB", (8, 8), color) for color in colors]
        if change_pixel:
            pages[0].putpixel((0, 0), (201, 30, 30))

        pdf_path = tmp_path / f"{document_id}.pdf"
        pages[0].save(pdf_path, format="PDF", save_all=True, append_images=pages[1:])
        documents.append({
            "document_id": document_id,
            "role": "evidence",
            "path": str(pdf_path),
            "pages": [],
        })
    changed = Image.new("RGB", (8, 8), (200, 30, 30))
    for x in range(4):
        for y in range(4):
            changed.putpixel((x, y), (230, 30, 30))

    pdf_path = tmp_path / "report-visible-change.pdf"
    changed.save(pdf_path, format="PDF")
    documents.append({
        "document_id": "report-visible-change",
        "role": "evidence",
        "path": str(pdf_path),
        "pages": [],
    })

    findings = check_images({"package_id": "pdf-images", "documents": documents})

    duplicate_groups = [
        {item["document_id"] for item in finding["evidence"]}
        for finding in findings
        if finding["type"] == "image_duplicate"
    ]
    assert {"report-a", "report-b"} in duplicate_groups
    assert {"report-a", "report-near"} in duplicate_groups
    assert all("report-different" not in group for group in duplicate_groups)
    assert all(
        "report-visible-change" not in {
            item["document_id"] for item in finding["evidence"]
        }
        for finding in findings
        if finding["type"] == "image_duplicate"
    )

    exact_match = next(
        finding for finding in findings
        if {item["document_id"] for item in finding["evidence"]}
        == {"report-a", "report-b"}
    )
    locations = {
        item["document_id"]: (item["page"], item["image_index"])
        for item in exact_match["evidence"]
    }
    assert locations == {"report-a": (2, 1), "report-b": (1, 1)}
    validate(exact_match, Finding)

def _one_pdf(path, images):
    images[0].save(path, format="PDF", save_all=True, append_images=images[1:])


# R17. Правило: значок, печать и повтор блока внутри одного файла не являются повторным использованием подтверждения.
# Пункт ТЗ: "Дополнительные направления. Проверка подтверждающих изображений": одинаковые и почти одинаковые изображения и повторное использование одного подтверждения. Подтверждение здесь отдельный материал, а не служебная картинка бланка.
# Ожидание: внутри каждого из трех PDF нет image_duplicate. Два разных файла с одной картинкой по-прежнему дают замечание в старых тестах.
def test_repeated_mark_inside_one_file_is_not_a_duplicate(tmp_path):
    icon = Image.new("RGB", (8, 8), (20, 40, 180))
    stamp = Image.new("RGB", (80, 40), (255, 255, 255))
    stamp.putpixel((4, 4), (20, 20, 80))
    stamp.putpixel((5, 5), (20, 20, 80))
    block = Image.new("RGB", (40, 24), (30, 30, 30))

    documents = []
    for document_id, frames in (
        ("icon", [icon, icon]),
        ("stamp", [stamp, stamp]),
        ("block", [block, block]),
    ):
        pdf_path = tmp_path / f"{document_id}.pdf"
        _one_pdf(pdf_path, frames)
        documents.append({
            "document_id": document_id,
            "role": "evidence",
            "path": str(pdf_path),
            "pages": [],
        })

    findings = check_images({"package_id": "form-marks", "documents": documents})
    assert [finding for finding in findings if finding["type"] == "image_duplicate"] == []


# R23. Отсутствие даты на скриншоте не является image_duplicate.
def test_screenshot_without_a_date_is_not_a_duplicate(tmp_path):
    shot = Image.new("RGB", (16, 16), (20, 40, 180))
    path = tmp_path / "screen.png"
    shot.save(path)
    findings = check_images({
        "package_id": "screen",
        "documents": [{
            "document_id": "screen",
            "role": "evidence",
            "path": str(path),
            "pages": [],
        }],
    })
    assert findings == []


def test_ignores_broken_pdf_and_checks_other_images(tmp_path, thresholds):
    image_a = tmp_path / "image-a.png"
    image_b = tmp_path / "image-b.png"
    broken_pdf = tmp_path / "broken.pdf"

    write_png(image_a, solid((200, 30, 30)))
    write_png(image_b, solid((200, 30, 30)))
    broken_pdf.write_bytes(b"not a PDF")

    documents = [
        {
            "document_id": "image-a",
            "role": "evidence",
            "path": str(image_a),
            "pages": [],
        },
        {
            "document_id": "broken-pdf",
            "role": "evidence",
            "path": str(broken_pdf),
            "pages": [],
        },
        {
            "document_id": "image-b",
            "role": "evidence",
            "path": str(image_b),
            "pages": [],
        },
    ]

    findings = check_images({
        "package_id": "broken-pdf-case",
        "documents": documents,
    })

    assert all(
        finding["confidence"] == thresholds["rule_confidence"]
        for finding in findings
    )

    duplicate_groups = [
        {item["document_id"] for item in finding["evidence"]}
        for finding in findings
        if finding["type"] == "image_duplicate"
    ]

    assert {"image-a", "image-b"} in duplicate_groups

def test_ignores_encrypted_pdf_and_checks_other_images(tmp_path):
    image_a = tmp_path / "image-a.png"
    image_b = tmp_path / "image-b.png"
    encrypted_pdf = tmp_path / "encrypted.pdf"

    write_png(image_a, solid((200, 30, 30)))
    write_png(image_b, solid((200, 30, 30)))

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("test-password")
    with encrypted_pdf.open("wb") as pdf_file:
        writer.write(pdf_file)

    documents = [
        {"document_id": "image-a", "role": "evidence", "path": str(image_a), "pages": []},
        {"document_id": "encrypted-pdf", "role": "evidence", "path": str(encrypted_pdf), "pages": []},
        {"document_id": "image-b", "role": "evidence", "path": str(image_b), "pages": []},
    ]

    findings = check_images({"package_id": "encrypted-pdf-case", "documents": documents})

    duplicate_groups = [
        {item["document_id"] for item in finding["evidence"]}
        for finding in findings
        if finding["type"] == "image_duplicate"
    ]
    assert {"image-a", "image-b"} in duplicate_groups