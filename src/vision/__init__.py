"""Поиск одинаковых и почти одинаковых изображений.

Пункт ТЗ: "Дополнительные направления", подраздел "Проверка подтверждающих изображений".
Точное совпадение файла, повтор одного и того же файла и небольшое изменение пикселей. Оба случая возвращают image_duplicate.
Обрезка, смена размера, цветокоррекция, текст со скриншота, интернет и оценка AI-генерации в этот модуль не входят.
Владелец: Снежана.

Вход: Package.
Выход: list[Finding], и только тип image_duplicate из VISION_FINDING_TYPES.
"""

from contracts import Finding, Package


def check_images(package: Package) -> list[Finding]:
    raise NotImplementedError("vision")
