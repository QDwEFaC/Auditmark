"""Пункт приложения, которое не повторяет позиции."""

id = "appendix"
name = "Приложение"
order = 60
note = "Приложение не повторяет позиции."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "appendix"
