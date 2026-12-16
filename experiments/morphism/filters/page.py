"""Страница, с которой читается только лист."""

id = "page"
name = "Лист"
order = 40
note = "Лист. Текст рисунка не читается, страница остается."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "page"
