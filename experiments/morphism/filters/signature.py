"""Блок подписей."""

id = "signature"
name = "Подписи"
order = 90
note = "Подписи."


def keep(vertex: dict) -> bool:
    return vertex.get("sign") == "signature"
