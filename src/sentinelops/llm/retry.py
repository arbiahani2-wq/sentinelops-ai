import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class RetryFailedError(RuntimeError):
    """Raised when an operation fails and retrying is stopped."""

    def __init__(
        self,
        *,
        attempts: int,
        last_error: Exception,
    ) -> None:
        self.attempts = attempts
        self.last_error = last_error
        super().__init__(
            f"Operation failed after {attempts} attempt(s): {last_error}"
        )


class RetryPolicy:
    """Execute an asynchronous operation with bounded retries."""

    def __init__(
        self,
        *,
        max_attempts: int = 3,
        delays_seconds: tuple[float, ...] = (1.0, 2.0),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1.")

        if len(delays_seconds) < max_attempts - 1:
            raise ValueError(
                "A delay must be provided between every retry."
            )

        if any(delay < 0 for delay in delays_seconds):
            raise ValueError("Retry delays cannot be negative.")

        self._max_attempts = max_attempts
        self._delays_seconds = delays_seconds
        self._sleep = sleep

    async def execute(
        self,
        operation: Callable[[int], Awaitable[T]],
    ) -> T:
        """Execute an operation and retry only recoverable errors.

        The operation receives its current attempt number (starting at 1).
        Exceptions must expose ``retryable=True`` to trigger another attempt.
        """

        for attempt in range(1, self._max_attempts + 1):
            try:
                return await operation(attempt)

            except Exception as exc:
                retryable = getattr(exc, "retryable", False)

                if not retryable or attempt == self._max_attempts:
                    raise RetryFailedError(
                        attempts=attempt,
                        last_error=exc,
                    ) from exc

                await self._sleep(self._delays_seconds[attempt - 1])

        raise RuntimeError("Unexpected retry policy termination.")
