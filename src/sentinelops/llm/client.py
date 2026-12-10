from typing import Any

import httpx


class OllamaClientError(RuntimeError):
    """Raised when communication with Ollama fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = True,
    ) -> None:
        self.status_code = status_code
        self.retryable = retryable
        super().__init__(message)


class OllamaClient:
    """Asynchronous HTTP client for a local Ollama server."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str = "qwen3.5:2b",
        timeout_seconds: float = 45.0,
        num_predict: int = 1000,
        temperature: float = 0.1,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url.strip():
            raise ValueError("Ollama base URL cannot be empty.")

        if not model.strip():
            raise ValueError("Ollama model cannot be empty.")

        if timeout_seconds <= 0:
            raise ValueError("Timeout must be greater than zero.")

        if num_predict <= 0:
            raise ValueError("num_predict must be greater than zero.")

        if temperature < 0:
            raise ValueError("Temperature cannot be negative.")

        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._num_predict = num_predict
        self._temperature = temperature
        self._transport = transport

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: str | dict[str, Any] | None = None,
    ) -> str:
        """Send a chat request and return the assistant content."""

        if not messages:
            raise ValueError("At least one message is required.")

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "think": False,
            "stream": False,
            "options": {
                "num_predict": self._num_predict,
                "temperature": self._temperature,
            },
        }

        if response_format is not None:
            payload["format"] = response_format

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    f"{self._base_url}/api/chat",
                    json=payload,
                )
                response.raise_for_status()

        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            retryable = (
                status_code in {408, 429}
                or status_code >= 500
            )

            raise OllamaClientError(
                f"Ollama returned HTTP {status_code}.",
                status_code=status_code,
                retryable=retryable,
            ) from exc

        except httpx.TimeoutException as exc:
            raise OllamaClientError(
                "Ollama request timed out.",
                retryable=True,
            ) from exc

        except httpx.HTTPError as exc:
            raise OllamaClientError(
                f"Could not communicate with Ollama: {exc}",
                retryable=True,
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise OllamaClientError(
                "Ollama returned invalid JSON.",
                retryable=True,
            ) from exc

        if not isinstance(data, dict):
            raise OllamaClientError(
                "Ollama returned an invalid response structure."
            )

        message = data.get("message")

        if not isinstance(message, dict):
            raise OllamaClientError(
                "Ollama response does not contain a message."
            )

        content = message.get("content")

        if not isinstance(content, str) or not content.strip():
            raise OllamaClientError(
                "Ollama returned empty assistant content."
            )

        return content.strip()
