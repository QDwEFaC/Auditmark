"""Пункт договора, который не закрывают построчно."""

id = "norm"
name = "Норма договора"
order = 50
note = "Норма договора, ее не закрывают построчно."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "norm"
