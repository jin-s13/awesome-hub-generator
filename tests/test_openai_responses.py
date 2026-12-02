"""Tests for the OpenAI-compatible Responses HTTP client."""

from __future__ import annotations

import json

import pytest
import requests

from scripts.llm_cache import LLMCallResult
from scripts.openai_responses import ResponseGenerationError, call_openai_responses, extract_response_text


def test_extract_response_text_from_output_items():
    data = {
        "output": [
            {
                "type": "reasoning",
                "summary": [{"type": "summary_text", "text": "thinking"}],
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "ok"},
                ],
            },
        ]
    }

    assert extract_response_text(data) == "ok"


def test_extract_response_text_prefers_final_answer_over_commentary():
    data = {"output": [
        {"type": "message", "phase": "commentary", "content": [{"type": "output_text", "text": '{"progress": "thinking"}'}]},
        {"type": "message", "phase": "final_answer", "content": [{"type": "output_text", "text": '{"answer": "complete"}'}]},
    ]}
    assert extract_response_text(data) == '{"answer": "complete"}'


def test_call_openai_responses_posts_standard_http_payload(monkeypatch):
    seen = {}

    class FakeResponse:
        def raise_for_status(self):
            seen["raised"] = True

        def json(self):
            return {
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": "hello"},
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 3,
                    "output_tokens": 2,
                    "total_tokens": 5,
                },
            }

    def fake_post(url, *, headers, json, timeout):
        seen["url"] = url
        seen["headers"] = headers
        seen["json"] = json
        seen["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("scripts.openai_responses.requests.post", fake_post)

    result = call_openai_responses(
        api_key="secret",
        base_url="https://example.test/v1/",
        model="test-model",
        messages=[{"role": "user", "content": "Hi"}],
        max_tokens=64,
        temperature=0.2,
    )

    assert isinstance(result, LLMCallResult)
    assert result.text == "hello"
    assert result.total_tokens == 5
    assert seen["url"] == "https://example.test/v1/responses"
    assert seen["headers"]["Authorization"] == "Bearer secret"
    assert seen["json"] == {
        "model": "test-model",
        "input": [{"role": "user", "content": "Hi"}],
        "max_output_tokens": 64,
        "temperature": 0.2,
    }
    assert seen["timeout"] == 60
    assert seen["raised"] is True


def _http_response(payload, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(payload).encode()
    return response


def _call(**kwargs):
    return call_openai_responses(
        api_key="test-key", base_url="https://example.test/v1", model="test-model",
        messages=[{"role": "user", "content": "Return JSON"}], max_tokens=8192, **kwargs,
    )


def test_json_mode_requests_constrained_output(monkeypatch):
    seen = []
    def post(url, **kwargs):
        seen.append(kwargs["json"])
        return _http_response({"status": "completed", "output": []})
    monkeypatch.setattr("scripts.openai_responses.requests.post", post)
    _call(json_mode=True)
    assert seen[0]["text"] == {"format": {"type": "json_object"}}


@pytest.mark.parametrize("status,reason", [("incomplete", "max_output_tokens"), ("failed", "server_error")])
def test_partial_responses_are_not_returned_as_success(monkeypatch, status, reason):
    payload = {
        "status": status,
        "incomplete_details": {"reason": reason} if status == "incomplete" else None,
        "error": {"code": reason} if status == "failed" else None,
        "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"outline": ["partial'}]}],
        "usage": {"output_tokens": 8192},
    }
    monkeypatch.setattr("scripts.openai_responses.requests.post", lambda *args, **kwargs: _http_response(payload))
    with pytest.raises(ResponseGenerationError) as error:
        _call()
    assert error.value.reason == reason
    assert "output_tokens=8192" in str(error.value)
    assert "partial" not in str(error.value)


def test_message_incomplete_status_is_checked(monkeypatch):
    payload = {"status": "completed", "output": [{"type": "message", "status": "incomplete", "content": []}]}
    monkeypatch.setattr("scripts.openai_responses.requests.post", lambda *args, **kwargs: _http_response(payload))
    with pytest.raises(ResponseGenerationError, match="response_status=incomplete"):
        _call()


def test_unsupported_json_mode_falls_back_without_changing_validation(monkeypatch):
    seen = []
    def post(url, **kwargs):
        seen.append(kwargs["json"])
        if len(seen) == 1:
            return _http_response({"error": {"message": "text.format json_object is not supported"}}, 400)
        return _http_response({"status": "completed", "output": []})
    monkeypatch.setattr("scripts.openai_responses.requests.post", post)
    _call(json_mode=True)
    assert "text" in seen[0]
    assert "text" not in seen[1]


def test_json_mode_does_not_hide_authentication_errors(monkeypatch):
    calls = []
    def post(*args, **kwargs):
        calls.append(kwargs)
        return _http_response({"error": {"message": "Unauthorized"}}, 401)
    monkeypatch.setattr("scripts.openai_responses.requests.post", post)
    with pytest.raises(requests.HTTPError):
        _call(json_mode=True)
    assert len(calls) == 1
