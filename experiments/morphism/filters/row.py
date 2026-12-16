"""Позиция с номером."""

id = "row"
name = "Позиция"
order = 10
note = "Позиция с номером."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "row"
