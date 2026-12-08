import httpx
import pytest

from sentinelops.collectors.prometheus import (
    PrometheusClient,
    PrometheusClientError,
)


@pytest.mark.asyncio
async def test_query_returns_prometheus_data() -> None:
    expected_data = {
        "resultType": "vector",
        "result": [{"metric": {"job": "prometheus"}, "value": [123, "1"]}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/query"
        assert request.url.params["query"] == "up"
        return httpx.Response(
            200,
            json={"status": "success", "data": expected_data},
        )

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.query("up")

    assert result == expected_data


@pytest.mark.asyncio
async def test_query_range_sends_parameters() -> None:
    expected_data = {
        "resultType": "matrix",
        "result": [],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/query_range"
        assert request.url.params["query"] == "up"
        assert request.url.params["start"] == "1000"
        assert request.url.params["end"] == "1300"
        assert request.url.params["step"] == "15s"
        return httpx.Response(
            200,
            json={"status": "success", "data": expected_data},
        )

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.query_range(
            expression="up",
            start=1000,
            end=1300,
            step="15s",
        )

    assert result == expected_data


@pytest.mark.asyncio
async def test_query_rejects_empty_expression() -> None:
    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
    ) as client:
        with pytest.raises(ValueError, match="cannot be empty"):
            await client.query("   ")


@pytest.mark.asyncio
async def test_query_handles_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(PrometheusClientError, match="HTTP 503"):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_handles_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Request timed out", request=request)

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(PrometheusClientError, match="timed out"):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_handles_connection_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(
            PrometheusClientError,
            match="Could not communicate with Prometheus",
        ):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_handles_invalid_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"invalid-json")

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(
            PrometheusClientError,
            match="Could not communicate with Prometheus",
        ):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_handles_prometheus_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "error",
                "errorType": "bad_data",
                "error": "Invalid PromQL expression",
            },
        )

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(
            PrometheusClientError,
            match="Invalid PromQL expression",
        ):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_handles_non_object_json_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(
            PrometheusClientError,
            match="Invalid JSON response",
        ):
            await client.query("up")


@pytest.mark.asyncio
async def test_query_rejects_invalid_data_format() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"status": "success", "data": []},
        )

    async with PrometheusClient(
        base_url="http://prometheus.test",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(
            PrometheusClientError,
            match="Invalid Prometheus response format",
        ):
            await client.query("up")
