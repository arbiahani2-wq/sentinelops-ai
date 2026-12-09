import pytest

from sentinelops.collectors.history import (
    PrometheusHistoryCollector,
    PrometheusHistoryCollectorError,
)
from sentinelops.models.anomaly import ResourceType


class FakeRangeClient:
    def __init__(self):
        self.calls = []

    async def query_range(self, expression, start, end, step):
        self.calls.append((expression, start, end, step))

        if "container_cpu_utilization_ratio" in expression:
            values = [[1000 + i * 60, str(10 + i / 100)] for i in range(21)]
        else:
            values = [[1000 + i * 60, "0.70"] for i in range(21)]

        return {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"container_name": "checkout"},
                    "values": values,
                }
            ],
        }


@pytest.mark.asyncio
async def test_collects_cpu_and_memory_history():
    client = FakeRangeClient()
    collector = PrometheusHistoryCollector(client)

    history = await collector.collect()

    cpu_key = (
        ResourceType.CONTAINER,
        "checkout",
        "cpu_utilization_percent",
    )
    memory_key = (
        ResourceType.CONTAINER,
        "checkout",
        "memory_utilization_ratio",
    )

    assert len(history[cpu_key]) == 21
    assert len(history[memory_key]) == 21
    assert history[cpu_key][0] == pytest.approx(10.0)
    assert history[memory_key][0] == pytest.approx(0.70)

    cpu_quality = history.quality[cpu_key]

    assert cpu_quality.sample_count == 21
    assert cpu_quality.invalid_sample_count == 0
    assert cpu_quality.expected_sample_count == 61
    assert cpu_quality.first_sample_at.timestamp() == pytest.approx(1000)
    assert cpu_quality.last_sample_at.timestamp() == pytest.approx(2200)
    assert cpu_quality.coverage_ratio == pytest.approx(21 / 61)
    assert cpu_quality.age_seconds == pytest.approx(
        client.calls[0][2] - 2200,
        abs=0.1,
    )


@pytest.mark.asyncio
async def test_uses_configured_rolling_window_and_step():
    client = FakeRangeClient()
    collector = PrometheusHistoryCollector(
        client,
        window_seconds=1800,
        step_seconds=30,
    )

    await collector.collect()

    assert len(client.calls) == 2

    for _, start, end, step in client.calls:
        assert end - start == pytest.approx(1800, abs=0.01)
        assert step == "30s"


@pytest.mark.asyncio
async def test_skips_non_finite_samples_and_sorts_timestamps():
    class NonFiniteClient:
        async def query_range(self, expression, start, end, step):
            return {
                "result": [
                    {
                        "metric": {"container_name": "checkout"},
                        "values": [
                            [120, "12"],
                            [60, "NaN"],
                            [90, "10"],
                        ],
                    }
                ]
            }

    collector = PrometheusHistoryCollector(NonFiniteClient())
    history = await collector.collect()

    key = (
        ResourceType.CONTAINER,
        "checkout",
        "cpu_utilization_percent",
    )

    assert history[key] == [10.0, 12.0]
    quality = history.quality[key]
    assert quality.sample_count == 2
    assert quality.invalid_sample_count == 1
    assert quality.first_sample_at.timestamp() == pytest.approx(90)
    assert quality.last_sample_at.timestamp() == pytest.approx(120)


@pytest.mark.asyncio
async def test_wraps_prometheus_range_query_errors():
    class BrokenClient:
        async def query_range(self, expression, start, end, step):
            raise RuntimeError("Prometheus unavailable")

    collector = PrometheusHistoryCollector(BrokenClient())

    with pytest.raises(PrometheusHistoryCollectorError):
        await collector.collect()
