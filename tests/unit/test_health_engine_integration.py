import pytest

from sentinelops.health.engine import HealthEngine
from sentinelops.models.health import HealthCheck, HealthStatus


class FakePrometheusClient:
    def __init__(self, response=None, error=None):
        self.response = response or {"result": []}
        self.error = error

    async def query(self, expression):
        if self.error:
            raise self.error
        return self.response


class FakeDockerCollector:
    def __init__(self, components=None, error=None):
        self.components = components or {}
        self.error = error
        self.called = False

    def collect(self):
        self.called = True
        if self.error:
            raise self.error
        return self.components


def make_prometheus_response():
    return {
        "result": [
            {
                "metric": {
                    "job": "prometheus",
                    "instance": "localhost:9090",
                },
                "value": [1733659200, "1"],
            }
        ]
    }


@pytest.mark.asyncio
async def test_health_engine_merges_prometheus_and_docker():
    prometheus = FakePrometheusClient(make_prometheus_response())
    docker = FakeDockerCollector(
        {
            "container:frontend": HealthCheck(
                status=HealthStatus.HEALTHY,
                message="Container is healthy",
            ),
            "container:checkout": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Container healthcheck is failing",
            ),
        }
    )

    snapshot = await HealthEngine(prometheus, docker).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
    assert snapshot.components["prometheus"].status == HealthStatus.HEALTHY
    assert snapshot.components["container:frontend"].status == HealthStatus.HEALTHY
    assert snapshot.components["container:checkout"].status == HealthStatus.UNHEALTHY
    assert docker.called is True


@pytest.mark.asyncio
async def test_health_engine_without_docker_collector():
    prometheus = FakePrometheusClient(make_prometheus_response())

    snapshot = await HealthEngine(prometheus).collect()

    assert snapshot.overall_status == HealthStatus.HEALTHY
    assert "prometheus" in snapshot.components
    assert not any(name.startswith("container:") for name in snapshot.components)


@pytest.mark.asyncio
async def test_health_engine_marks_docker_collection_failure_unknown():
    prometheus = FakePrometheusClient(make_prometheus_response())
    docker = FakeDockerCollector(error=ConnectionError("Docker unavailable"))

    snapshot = await HealthEngine(prometheus, docker).collect()

    assert snapshot.overall_status == HealthStatus.UNKNOWN
    assert snapshot.components["prometheus"].status == HealthStatus.HEALTHY
    assert snapshot.components["docker"].status == HealthStatus.UNKNOWN


@pytest.mark.asyncio
async def test_health_engine_collects_docker_even_if_prometheus_fails():
    prometheus = FakePrometheusClient(error=ConnectionError("Prometheus unavailable"))
    docker = FakeDockerCollector(
        {
            "container:frontend": HealthCheck(
                status=HealthStatus.HEALTHY,
            )
        }
    )

    snapshot = await HealthEngine(prometheus, docker).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
    assert snapshot.components["prometheus"].status == HealthStatus.UNHEALTHY
    assert snapshot.components["container:frontend"].status == HealthStatus.HEALTHY
    assert docker.called is True


@pytest.mark.asyncio
async def test_unhealthy_status_takes_priority_over_unknown():
    prometheus = FakePrometheusClient(make_prometheus_response())
    docker = FakeDockerCollector(
        {
            "container:cart": HealthCheck(status=HealthStatus.UNKNOWN),
            "container:checkout": HealthCheck(status=HealthStatus.UNHEALTHY),
        }
    )

    snapshot = await HealthEngine(prometheus, docker).collect()

    assert snapshot.overall_status == HealthStatus.UNHEALTHY
