"""Bounded, schema-constrained Ollama client for LIDSS Agent 1."""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict, Optional

import ollama
import requests

MODEL_NAME = os.getenv("LIDSS_OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_TIMEOUT = float(os.getenv("LIDSS_OLLAMA_TIMEOUT_SECONDS", "42"))


def ask_local_llm(
    prompt: str, *, response_schema: Optional[Dict[str, Any]] = None,
    timeout_seconds: Optional[float] = None,
    caller: str = "Agent 1",
) -> str:
    """Return one JSON response. Ollama enforces the supplied JSON schema when available."""
    timeout = max(3.0, min(float(timeout_seconds or DEFAULT_TIMEOUT), DEFAULT_TIMEOUT))
    started = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    print(f"[{started}] {caller}: Qwen {MODEL_NAME} is active; requesting an evidence-grounded response.", flush=True)
    client = ollama.Client(host=OLLAMA_HOST, timeout=timeout)
    try:
        response = client.chat(
            model=MODEL_NAME,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a careful LIDSS evidence-only extractor. "
                        "Return exactly one JSON object matching the supplied schema. "
                        "Never invent values, years, units, locations, sources or quotations. "
                        "If the evidence does not contain the requested fact, return missing."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            stream=False,
            format=response_schema or "json",
            options={
                "temperature": 0,
                "top_p": 0.1,
                "repeat_penalty": 1.15,
                "num_predict": 700,
                "num_ctx": 8192,
            },
        )
    except Exception as exc:
        print(f"{caller}: Qwen request failed ({type(exc).__name__}).", flush=True)
        raise
    message = response.get("message") or {}
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Ollama returned an empty response")
    print(f"{caller}: Qwen response completed.", flush=True)
    return content.strip()


def get_ollama_health() -> Dict[str, Any]:
    try:
        response = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=(2, 5))
        response.raise_for_status()
        models = response.json().get("models", [])
        names = {str(item.get("name") or item.get("model") or "").strip() for item in models}
        installed = any(name == MODEL_NAME or name.split(":")[0] == MODEL_NAME.split(":")[0] for name in names)
        return {
            "service_status": "online", "model_name": MODEL_NAME,
            "model_installed": installed,
            "model_status": "available" if installed else "not_installed",
            "host": OLLAMA_HOST,
            "checked_at": datetime.now().astimezone().isoformat(),
            "message": "Ollama is reachable." if installed else f"Ollama is reachable, but {MODEL_NAME} is not installed.",
        }
    except Exception as exc:
        return {
            "service_status": "offline", "model_name": MODEL_NAME,
            "model_installed": False, "model_status": "unavailable",
            "host": OLLAMA_HOST,
            "checked_at": datetime.now().astimezone().isoformat(),
            "message": f"Ollama health check failed: {type(exc).__name__}: {str(exc)[:160]}",
        }


def test_llm():
    import json
    result = ask_local_llm('{"ping": "Return exactly {\"ok\": true} as JSON."}')
    try:
        return json.loads(result)
    except json.JSONDecodeError:
        return {"raw_response": result}
