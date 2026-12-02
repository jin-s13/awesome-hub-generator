"""OpenAI-compatible Responses API helpers."""

from __future__ import annotations

import logging
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)


class ResponseGenerationError(RuntimeError):
    """A successful HTTP request did not produce a complete model response."""

    def __init__(self, status: str, reason: str, *, output_tokens=0, max_tokens=0):
        self.status = status
        self.reason = reason
        self.category = "incomplete_response" if status == "incomplete" else "response_failed"
        super().__init__(
            f"response_status={status} reason={reason} "
            f"output_tokens={output_tokens} max_output_tokens={max_tokens}"
        )


def _json_mode_unsupported(response) -> bool:
    if getattr(response, "status_code", None) not in (400, 422):
        return False
    try:
        error = response.json().get("error") or {}
    except (ValueError, AttributeError):
        return False
    description = str(error).lower()
    return (
        any(word in description for word in ("json_object", "text.format", "response_format"))
        and any(word in description for word in ("unsupported", "not support", "not allowed", "unknown", "不支持"))
    )

try:
    from scripts.llm_cache import (
        LLMCallResult,
        estimate_tokens_from_messages,
        estimate_tokens_from_text,
        usage_from_provider,
    )
except ImportError:
    from llm_cache import (  # type: ignore
        LLMCallResult,
        estimate_tokens_from_messages,
        estimate_tokens_from_text,
        usage_from_provider,
    )


def extract_response_text(data: Dict[str, Any]) -> str:
    """Extract assistant text from an OpenAI-compatible Responses payload."""
    chunks: List[str] = []
    outputs = data.get("output") or []
    final_answers = [
        item for item in outputs
        if isinstance(item, dict) and item.get("type") == "message" and item.get("phase") == "final_answer"
    ]
    for output in final_answers or outputs:
        if not isinstance(output, dict) or output.get("type") != "message":
            continue
        for content in output.get("content") or []:
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text") or ""
                if text:
                    chunks.append(str(text))
    return "\n".join(chunks).strip()


def call_openai_responses(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: List[Dict[str, Any]],
    max_tokens: int,
    temperature: float = 0.1,
    timeout: int = 60,
    json_mode: bool = False,
) -> LLMCallResult:
    """Call an OpenAI-compatible HTTP /responses endpoint."""
    payload = {
        "model": model,
        "input": messages,
        "max_output_tokens": max_tokens,
        "temperature": temperature,
    }
    if json_mode:
        payload["text"] = {"format": {"type": "json_object"}}
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    response = requests.post(
        f"{base_url.rstrip('/')}/responses",
        headers=headers,
        json=payload,
        timeout=timeout,
    )
    if json_mode and _json_mode_unsupported(response):
        logger.warning("Provider does not support JSON mode; using prompt constraints and strict response validation")
        payload = {key: value for key, value in payload.items() if key != "text"}
        response = requests.post(
            f"{base_url.rstrip('/')}/responses", headers=headers, json=payload, timeout=timeout,
        )
    response.raise_for_status()
    data = response.json()
    status = data.get("status")
    for item in data.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message" and item.get("status") in ("incomplete", "failed"):
            status = item["status"]
            break
    if status in ("incomplete", "failed", "cancelled") or data.get("error"):
        reason = (data.get("incomplete_details") or {}).get("reason") or (data.get("error") or {}).get("code") or "unknown"
        raise ResponseGenerationError(
            status or "failed", reason,
            output_tokens=(data.get("usage") or {}).get("output_tokens", 0), max_tokens=max_tokens,
        )
    text = extract_response_text(data)
    usage = usage_from_provider(
        data.get("usage"),
        prompt_fallback=estimate_tokens_from_messages(messages),
        completion_fallback=estimate_tokens_from_text(text),
    )
    return LLMCallResult.from_text(text, usage)
