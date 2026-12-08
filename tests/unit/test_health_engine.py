import pytest

from sentinelops.health.engine import HealthEngine
from sentinelops.models.health import HealthStatus


class FakePrometheusClient:
    def __init__(self, response=None, error=None):
        self.response = response or {"result": []}
        self.error = error
        self.queries = []

    async def query(self, expression):
        self.queries.append(expression)

        if self.error:
            raise self.error

        return self.response


def make_response(*targets):
    return {
        "result": [
            {
                "metric": {
                    "job": job,
                    "instance": instance,
                },
                "value": [1733659200, str(status)],
            }
            for job, instance, status in targets
        ]
    }


@pytest.mark.asyncio
async def test_collect_all_healthy_targets():
    client = FakePrometheusClient(
        make_response(
            ("prometheus", "localhost:9090", 1),
            ("ad", "ad:8080", 1),
        )
    )

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.HEALTHY
    assert snapshot.components["prometheus"].status == HealthStatus.HEALTHY
    assert snapshot.components["target:ad:ad:8080"].status == HealthStatus.HEALTHY
    assert client.queries == ["up"]


@pytest.mark.asyncio
async def test_collect_detects_unhealthy_target():
    client = FakePrometheusClient(make_response(("ad", "ad:8080", 0)))

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
    assert snapshot.components["target:ad:ad:8080"].status == HealthStatus.UNHEALTHY


@pytest.mark.asyncio
async def test_collect_without_targets_is_degraded():
    client = FakePrometheusClient({"result": []})

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.DEGRADED
    assert snapshot.components["prometheus"].status == HealthStatus.DEGRADED


@pytest.mark.asyncio
async def test_collect_handles_prometheus_connection_error():
    client = FakePrometheusClient(error=ConnectionError("Connection refused"))

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
    assert snapshot.components["prometheus"].status == HealthStatus.UNHEALTHY
    assert "Connection refused" in snapshot.components["prometheus"].message


@pytest.mark.asyncio
async def test_collect_handles_invalid_response():
    client = FakePrometheusClient({"unexpected": []})

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY


@pytest.mark.asyncio
async def test_collect_handles_missing_job_label():
    client = FakePrometheusClient(
        {
            "result": [
                {
                    "metric": {"instance": "localhost:9090"},
                    "value": [1733659200, "1"],
                }
            ]
        }
    )

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY


@pytest.mark.asyncio
async def test_collect_handles_missing_instance_label():
    client = FakePrometheusClient(
        {
            "result": [
                {
                    "metric": {"job": "prometheus"},
                    "value": [1733659200, "1"],
                }
            ]
        }
    )

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY


@pytest.mark.asyncio
async def test_collect_handles_invalid_sample():
    client = FakePrometheusClient(
        {
            "result": [
                {
                    "metric": {
                        "job": "prometheus",
                        "instance": "localhost:9090",
                    },
                    "value": ["invalid"],
                }
            ]
        }
    )

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["invalid", "NaN", "inf", "2"])
async def test_collect_handles_invalid_target_status(value):
    client = FakePrometheusClient(
        {
            "result": [
                {
                    "metric": {
                        "job": "prometheus",
                        "instance": "localhost:9090",
                    },
                    "value": [1733659200, value],
                }
            ]
        }
    )

    snapshot = await HealthEngine(client).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
