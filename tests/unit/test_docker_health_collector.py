import pytest

from sentinelops.health.docker import (
    DockerHealthCollector,
    DockerHealthCollectorError,
)
from sentinelops.models.health import HealthStatus


class FakeContainer:
    def __init__(self, name, state, healthcheck=None, restart_count=0):
        self.name = name
        self.attrs = {
            "State": state,
            "Config": {
                "Healthcheck": healthcheck,
            },
            "RestartCount": restart_count,
        }


class FakeContainerManager:
    def __init__(self, containers=None, error=None):
        self._containers = containers or []
        self._error = error
        self.call_args = None

    def list(self, all=False, sparse=True):
        self.call_args = {"all": all, "sparse": sparse}

        if self._error:
            raise self._error

        return self._containers


class FakeDockerClient:
    def __init__(self, containers=None, error=None):
        self.containers = FakeContainerManager(containers, error)


@pytest.fixture
def collector():
    client = FakeDockerClient(
        [
            FakeContainer(
                "frontend",
                {"Status": "running", "Health": {"Status": "healthy"}},
                {"Test": ["CMD", "check"]},
            ),
            FakeContainer(
                "checkout",
                {"Status": "running", "Health": {"Status": "unhealthy"}},
                {"Test": ["CMD", "check"]},
                restart_count=1,
            ),
        ]
    )
    return DockerHealthCollector(client), client


def test_collect_returns_container_health(collector):
    engine, client = collector

    components = engine.collect()

    assert components["container:frontend"].status == HealthStatus.HEALTHY
    assert components["container:checkout"].status == HealthStatus.UNHEALTHY
    assert client.containers.call_args == {"all": True, "sparse": False}


def test_collect_includes_restart_count(collector):
    engine, _ = collector

    components = engine.collect()

    assert components["container:checkout"].details["restart_count"] == 1


def test_collect_detects_starting_container():
    client = FakeDockerClient(
        [
            FakeContainer(
                "checkout",
                {"Status": "running", "Health": {"Status": "starting"}},
                {"Test": ["CMD", "check"]},
            )
        ]
    )

    components = DockerHealthCollector(client).collect()

    assert components["container:checkout"].status == HealthStatus.DEGRADED


def test_collect_marks_running_container_without_healthcheck_unknown():
    client = FakeDockerClient([FakeContainer("cart", {"Status": "running"})])

    components = DockerHealthCollector(client).collect()
    check = components["container:cart"]

    assert check.status == HealthStatus.UNKNOWN
    assert check.details["healthcheck_configured"] is False


def test_collect_detects_exited_container():
    client = FakeDockerClient([FakeContainer("checkout", {"Status": "exited"})])

    components = DockerHealthCollector(client).collect()

    assert components["container:checkout"].status == HealthStatus.UNHEALTHY


def test_collect_detects_restarting_container():
    client = FakeDockerClient([FakeContainer("checkout", {"Status": "restarting"})])

    components = DockerHealthCollector(client).collect()

    assert components["container:checkout"].status == HealthStatus.DEGRADED


def test_collect_detects_oom_killed_container():
    client = FakeDockerClient(
        [
            FakeContainer(
                "checkout",
                {"Status": "running", "OOMKilled": True},
            )
        ]
    )

    components = DockerHealthCollector(client).collect()
    check = components["container:checkout"]

    assert check.status == HealthStatus.UNHEALTHY
    assert check.details["oom_killed"] is True


def test_collect_handles_disabled_healthcheck():
    client = FakeDockerClient(
        [
            FakeContainer(
                "cart",
                {"Status": "running"},
                {"Test": ["NONE"]},
            )
        ]
    )

    components = DockerHealthCollector(client).collect()

    assert components["container:cart"].status == HealthStatus.UNKNOWN
    assert components["container:cart"].details["healthcheck_configured"] is False


def test_collect_wraps_docker_api_errors():
    client = FakeDockerClient(error=ConnectionError("Docker unavailable"))

    with pytest.raises(DockerHealthCollectorError):
        DockerHealthCollector(client).collect()


def test_collect_rejects_invalid_container_inspection():
    client = FakeDockerClient([FakeContainer("checkout", "invalid-state")])

    with pytest.raises(DockerHealthCollectorError):
        DockerHealthCollector(client).collect()
