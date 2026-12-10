import pytest

from sentinelops.llm.retry import RetryFailedError, RetryPolicy


class TemporaryError(RuntimeError):
    retryable = True


class PermanentError(RuntimeError):
    retryable = False


@pytest.mark.asyncio
async def test_first_attempt_succeeds():
    calls = []

    async def operation(attempt):
        calls.append(attempt)
        return "success"

    policy = RetryPolicy()

    result = await policy.execute(operation)

    assert result == "success"
    assert calls == [1]


@pytest.mark.asyncio
async def test_retries_then_succeeds():
    calls = []
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    async def operation(attempt):
        calls.append(attempt)

        if attempt < 3:
            raise TemporaryError("Temporary failure")

        return "success"

    policy = RetryPolicy(sleep=fake_sleep)

    result = await policy.execute(operation)

    assert result == "success"
    assert calls == [1, 2, 3]
    assert delays == [1.0, 2.0]


@pytest.mark.asyncio
async def test_stops_after_three_failed_attempts():
    calls = []
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    async def operation(attempt):
        calls.append(attempt)
        raise TemporaryError("Still unavailable")

    policy = RetryPolicy(sleep=fake_sleep)

    with pytest.raises(RetryFailedError) as exc_info:
        await policy.execute(operation)

    assert exc_info.value.attempts == 3
    assert isinstance(exc_info.value.last_error, TemporaryError)
    assert calls == [1, 2, 3]
    assert delays == [1.0, 2.0]


@pytest.mark.asyncio
async def test_permanent_error_stops_immediately():
    calls = []
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    async def operation(attempt):
        calls.append(attempt)
        raise PermanentError("Forbidden")

    policy = RetryPolicy(sleep=fake_sleep)

    with pytest.raises(RetryFailedError) as exc_info:
        await policy.execute(operation)

    assert exc_info.value.attempts == 1
    assert calls == [1]
    assert delays == []


def test_rejects_zero_attempts():
    with pytest.raises(ValueError, match="at least 1"):
        RetryPolicy(max_attempts=0)


def test_rejects_missing_delays():
    with pytest.raises(ValueError, match="delay"):
        RetryPolicy(max_attempts=3, delays_seconds=(1.0,))


def test_rejects_negative_delays():
    with pytest.raises(ValueError, match="negative"):
        RetryPolicy(delays_seconds=(1.0, -2.0))
