import json

import httpx
import pytest

from sentinelops.llm import OllamaClient, OllamaClientError


def make_client(handler):
    return OllamaClient(
        base_url="http://ollama.test",
        model="qwen3.5:2b",
        timeout_seconds=5,
        num_predict=150,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_chat_returns_assistant_content():
    captured = {}

    def handler(request):
        captured["payload"] = json.loads(request.content)

        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "Runbook explanation.",
                }
            },
            request=request,
        )

    client = make_client(handler)

    result = await client.chat(
        [{"role": "user", "content": "Explain the runbook."}]
    )

    assert result == "Runbook explanation."
    assert captured["payload"]["model"] == "qwen3.5:2b"
    assert captured["payload"]["think"] is False
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["options"]["num_predict"] == 150
    assert captured["payload"]["options"]["temperature"] == 0.1


@pytest.mark.asyncio
async def test_chat_includes_response_format():
    captured = {}

    def handler(request):
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"message": {"content": '{"summary": "Valid summary."}'}},
            request=request,
        )

    client = make_client(handler)

    await client.chat(
        [{"role": "user", "content": "Return JSON."}],
        response_format="json",
    )

    assert captured["payload"]["format"] == "json"


@pytest.mark.asyncio
async def test_chat_rejects_empty_messages():
    client = make_client(
        lambda request: httpx.Response(200, request=request)
    )

    with pytest.raises(ValueError, match="At least one message"):
        await client.chat([])


@pytest.mark.asyncio
async def test_http_401_is_not_retryable():
    def handler(request):
        return httpx.Response(401, request=request)

    client = make_client(handler)

    with pytest.raises(OllamaClientError) as exc_info:
        await client.chat([{"role": "user", "content": "Test"}])

    assert exc_info.value.status_code == 401
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_http_503_is_retryable():
    def handler(request):
        return httpx.Response(503, request=request)

    client = make_client(handler)

    with pytest.raises(OllamaClientError) as exc_info:
        await client.chat([{"role": "user", "content": "Test"}])

    assert exc_info.value.status_code == 503
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_timeout_is_retryable():
    def handler(request):
        raise httpx.ReadTimeout(
            "Request timed out.",
            request=request,
        )

    client = make_client(handler)

    with pytest.raises(OllamaClientError) as exc_info:
        await client.chat([{"role": "user", "content": "Test"}])

    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_invalid_json_response_is_rejected():
    def handler(request):
        return httpx.Response(
            200,
            content=b"not valid json",
            request=request,
        )

    client = make_client(handler)

    with pytest.raises(OllamaClientError, match="invalid JSON"):
        await client.chat([{"role": "user", "content": "Test"}])


@pytest.mark.asyncio
async def test_missing_message_is_rejected():
    def handler(request):
        return httpx.Response(
            200,
            json={"done": True},
            request=request,
        )

    client = make_client(handler)

    with pytest.raises(OllamaClientError, match="does not contain a message"):
        await client.chat([{"role": "user", "content": "Test"}])


@pytest.mark.asyncio
async def test_empty_assistant_content_is_rejected():
    def handler(request):
        return httpx.Response(
            200,
            json={"message": {"content": "  "}},
            request=request,
        )

    client = make_client(handler)

    with pytest.raises(OllamaClientError, match="empty assistant content"):
        await client.chat([{"role": "user", "content": "Test"}])
