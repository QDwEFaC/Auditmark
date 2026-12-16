"""Ячейка и колонка внутри строки."""

id = "cell"
name = "Ячейка"
order = 100
on = False
note = "Ячейка и колонка внутри строки."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "cell"
