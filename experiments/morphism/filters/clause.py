"""Пункт, который закрывает другой документ."""

id = "clause"
name = "Пункт"
order = 30
note = "Пункт, который закрывает другой документ."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "clause"
