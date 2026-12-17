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


def _endpoint(url: str) -> str:
    base = url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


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
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "user", "content": _prompt(left, right)}],
    }
    try:
        response = httpx.post(_endpoint(url), headers=headers, json=body, timeout=_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None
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
    for origin in left:
        if not still_listening():
            break
        for other in right:
            if not still_listening():
                break
            strength = _ask(url, token, model, _clip(origin.get("text") or ""), _clip(other.get("text") or ""))
            if strength is None or strength <= 0:
                continue
            found.append({
                "source": origin["id"],
                "target": other["id"],
                "strength": round(strength, 3),
            })
    return found
