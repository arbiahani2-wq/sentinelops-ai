from __future__ import annotations

from typing import Any

import httpx

from sentinelops.core.config import get_settings


class PrometheusClientError(Exception):
    """Raised when a Prometheus API request fails."""


class PrometheusClient:
    """Asynchronous client for the Prometheus HTTP API."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_settings()

        self.base_url = (base_url or settings.prometheus_url).rstrip("/")
        timeout = (
            timeout_seconds if timeout_seconds is not None else settings.prometheus_timeout_seconds
        )

        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
        )

    async def query(self, expression: str) -> dict[str, Any]:
        """Execute an instant PromQL query."""
        return await self._get_data(
            "/api/v1/query",
            {"query": expression},
        )

    async def query_range(
        self,
        expression: str,
        start: str | int | float,
        end: str | int | float,
        step: str,
    ) -> dict[str, Any]:
        """Execute a range PromQL query."""
        return await self._get_data(
            "/api/v1/query_range",
            {
                "query": expression,
                "start": start,
                "end": end,
                "step": step,
            },
        )

    async def _get_data(
        self,
        endpoint: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        expression = params.get("query", "")

        if not isinstance(expression, str) or not expression.strip():
            raise ValueError("PromQL expression cannot be empty.")

        try:
            response = await self._http.get(endpoint, params=params)
            response.raise_for_status()
            payload = response.json()

        except httpx.TimeoutException as exc:
            raise PrometheusClientError("Prometheus request timed out.") from exc

        except httpx.HTTPStatusError as exc:
            raise PrometheusClientError(
                f"Prometheus returned HTTP {exc.response.status_code}."
            ) from exc

        except (httpx.HTTPError, ValueError) as exc:
            raise PrometheusClientError(f"Could not communicate with Prometheus: {exc}") from exc

        if not isinstance(payload, dict) or payload.get("status") != "success":
            detail = (
                payload.get("error", "Unknown Prometheus API error")
                if isinstance(payload, dict)
                else "Invalid JSON response"
            )
            raise PrometheusClientError(str(detail))

        data = payload.get("data")

        if not isinstance(data, dict):
            raise PrometheusClientError("Invalid Prometheus response format.")

        return data

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._http.aclose()

    async def __aenter__(self) -> PrometheusClient:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()
