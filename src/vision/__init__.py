"""Поиск одинаковых и почти одинаковых изображений.

Пункт ТЗ: "Дополнительные направления", подраздел "Проверка подтверждающих изображений".
Точное совпадение и небольшое изменение пикселей между разными файлами возвращают image_duplicate.
Повтор служебной картинки внутри одного файла игнорируется.
Обрезка, смена размера, цветокоррекция, текст со скриншота, интернет и оценка AI-генерации в этот модуль не входят.
Владелец: Снежана.

Вход: Package.
Выход: list[Finding], и только тип image_duplicate из VISION_FINDING_TYPES.
"""
import json
import logging
from itertools import combinations
from pathlib import Path

from PIL import Image, ImageChops
from pypdf import PdfReader
from pypdf.errors import LimitReachedError, PdfReadError

from contracts import Finding, FindingType, Package, Severity

IMAGE_SUFFIXES = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}

def _images_from_document(document: dict):
    path = Path(document["path"])

    if path.suffix.lower() == ".pdf":
        try:
            extracted_images = []
            reader = PdfReader(path)

            for page_number, page in enumerate(reader.pages, start=1):
                images = page.images
                for index in range(len(images)):
                    try:
                        image = images[index].image.convert("RGB")
                    except (LimitReachedError, Image.DecompressionBombError):
                        logging.getLogger(__name__).warning(
                            "Пропущено слишком большое изображение %s, стр. %d, номер %d",
                            path.name, page_number, index + 1,
                        )
                        continue
                    extracted_images.append((document["document_id"], page_number, index + 1, image))
        except PdfReadError:
            return

        yield from extracted_images

    elif path.suffix.lower() in IMAGE_SUFFIXES:
        with Image.open(path) as image:
            yield (
                document["document_id"],
                1,
                1,
                image.convert("RGB"),
            )


def check_images(package: Package) -> list[Finding]:
    images = [
        image
        for document in package["documents"]
        for image in _images_from_document(document)
    ]
    findings = []
    thresholds_path = Path(__file__).resolve().parents[2] / "sch" / "thresholds.json"
    thresholds = json.loads(thresholds_path.read_text(encoding="utf-8"))

    for finding_number, (first, second) in enumerate(combinations(images, 2), start=1):
    
        if first[0] == second[0]:
            continue

        first_image = first[3]
        second_image = second[3]

        if first_image.size != second_image.size:
            continue

        difference = ImageChops.difference(first_image, second_image)
        if any(channel_max > 1 for _, channel_max in difference.getextrema()):
            continue

        findings.append({
            "finding_id": f"image-duplicate-{finding_number}",
            "type": FindingType.IMAGE_DUPLICATE,
            "severity": Severity.LOW,
            "confidence": float(thresholds["rule_confidence"]),
            "summary": "Найдены одинаковые или почти одинаковые изображения.",
            "manual_review": True,
            "recommendation": "Проверьте, не использовано ли подтверждение повторно.",
            "expected": None,
            "actual": None,
            "evidence": [
                {"document_id": item[0], "page": item[1], "image_index": item[2]}
                for item in (first, second)
            ],
        })

    return findings
