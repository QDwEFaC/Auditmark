"""Общий вид замечания. Файл на "_" загрузчик не берет как проверку."""


def finding(check: str, note: str, origin: dict, other: dict) -> dict:
    return {
        "check": check,
        "note": note,
        "source": origin["id"],
        "target": other["id"],
        "sourceDoc": origin["doc"],
        "sourceTitle": origin["title"],
        "sourcePage": origin["page"],
        "targetDoc": other["doc"],
        "targetTitle": other["title"],
        "targetPage": other["page"],
    }
