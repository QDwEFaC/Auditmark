"""Итоговая строка."""

id = "total"
name = "Итог"
order = 20
note = "Итоговая строка."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "total"
