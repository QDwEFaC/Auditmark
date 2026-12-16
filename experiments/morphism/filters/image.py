"""Рисунок."""

id = "image"
name = "Рисунок"
order = 80
note = "Рисунок."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "image"
