"""Связь через удаленный сервер в формате OpenAI."""

from __future__ import annotations

import json
import re

import httpx

from experiments.morphism.plugins import current_agent, still_listening

id = "agent"
name = "AI Agent"
order = 30

_CLIP = 6000
_TIMEOUT = 90.0


def _request(url: str, token: str, body: dict | None = None) -> dict:
    base = url.strip().rstrip("/").removesuffix("/chat/completions").removesuffix("/models")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        address = httpx.URL(base)
        if address.scheme not in ("http", "https") or not address.host or address.userinfo or address.query or address.fragment:
            raise httpx.InvalidURL("base")
        # Tailscale routes private hosts directly. Keep system proxies for public APIs.
        options = {"headers": headers}
        if address.host.rstrip(".").endswith(".ts.net"):
            options["trust_env"] = False
        if body is None:
            response = httpx.get(base + "/models", timeout=15, **options)
        else:
            response = httpx.post(base + "/chat/completions", json=body, timeout=_TIMEOUT, **options)
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        hint = "Проверьте токен и права доступа." if code in (401, 403) else "Проверьте URL, модель и лимиты."
        raise ValueError(f"AI Agent · HTTP {code}. {hint}") from None
    except (httpx.InvalidURL, UnicodeError, httpx.LocalProtocolError):
        raise ValueError("Проверьте URL и формат API-токена.") from None
    except httpx.HTTPError:
        raise ValueError("Нет ответа от сервера модели. Проверьте подключение и URL.") from None
    except ValueError:
        raise ValueError("Сервер модели вернул некорректный JSON.") from None
    if not isinstance(payload, dict) or payload.get("error"):
        raise ValueError("Ошибка API модели. Проверьте настройки агента.")
    return payload


def list_models(url: str, token: str) -> list[str]:
    rows = _request(url, token).get("data")
    if not isinstance(rows, list):
        raise ValueError("Сервер не поддерживает список моделей. Введите ID вручную.")
    return sorted({row["id"].strip() for row in rows if isinstance(row, dict)
                   and isinstance(row.get("id"), str) and row["id"].strip()})


def _clip(text: str) -> str:
    flat = " ".join((text or "").split())
    if len(flat) <= _CLIP:
        return flat
    return flat[:_CLIP]


def _prompt(left: str, right: str) -> str:
    return (
        "Два фрагмента. Оцени, одна ли это работа.\n"
        'Верни только JSON вида {"strength": 0.0}.\n'
        "1 значит одна и та же работа, 0 значит разные работы.\n\n"
        f"Источник:\n{left}\n\n"
        f"Подтверждение:\n{right}\n"
    )


def _strength(content: str) -> float | None:
    match = re.search(r"\{.*\}", content, re.S)
    if match is None:
        return None
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or "strength" not in payload:
        return None
    try:
        value = float(payload["strength"])
    except (TypeError, ValueError):
        return None
    if value < 0 or value > 1:
        return None
    return value


def _ask(url: str, token: str, model: str, left: str, right: str) -> float | None:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": _prompt(left, right)}],
    }
    payload = _request(url, token, body)
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("Модель не вернула ответ Chat Completions.") from None
    if not isinstance(content, str):
        return None
    return _strength(content)


def links(left: list[dict], right: list[dict]) -> list[dict]:
    agent = current_agent() or {}
    url = str(agent.get("url") or "").strip()
    token = str(agent.get("token") or "").strip()
    model = str(agent.get("model") or "").strip()
    if not url or not model:
        return []
    found = []
    emit = agent.get("_progress")
    stats = {"left": len(left), "right": len(right), "sent": 0, "answers": 0, "valid": 0}
    if emit:
        emit({"inference": stats.copy()})
    for origin in left:
        if not still_listening():
            break
        for other in right:
            if not still_listening():
                break
            stats["sent"] += 1
            if emit:
                emit({"inference": stats.copy()})
            strength = _ask(url, token, model, _clip(origin.get("text") or ""), _clip(other.get("text") or ""))
            stats["answers"] += 1
            stats["valid"] += int(strength is not None)
            if emit:
                emit({"inference": stats.copy()})
            if strength is None or strength <= 0:
                continue
            found.append({
                "source": origin["id"],
                "target": other["id"],
                "strength": round(strength, 3),
            })
    return found
