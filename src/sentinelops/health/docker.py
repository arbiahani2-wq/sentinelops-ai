from typing import Any, Protocol

from sentinelops.models.health import HealthCheck, HealthStatus


class DockerContainer(Protocol):
    name: str
    attrs: dict[str, Any]


class DockerContainerManager(Protocol):
    def list(
        self,
        all: bool = False,
        sparse: bool = True,
    ) -> list[DockerContainer]: ...


class DockerClient(Protocol):
    containers: DockerContainerManager


class DockerHealthCollectorError(Exception):
    """Raised when Docker container health cannot be collected."""


class DockerHealthCollector:
    def __init__(self, client: DockerClient) -> None:
        self._client = client

    def collect(self) -> dict[str, HealthCheck]:
        try:
            containers = self._client.containers.list(
                all=True,
                sparse=False,
            )
        except Exception as exc:
            raise DockerHealthCollectorError("Failed to retrieve Docker containers") from exc

        components = {}

        for container in containers:
            attrs = container.attrs
            state = attrs.get("State", {})
            config = attrs.get("Config", {})

            if not isinstance(state, dict) or not isinstance(config, dict):
                raise DockerHealthCollectorError(
                    f"Invalid Docker inspection data for {container.name}"
                )

            components[f"container:{container.name}"] = self._build_check(
                state,
                config,
                attrs.get("RestartCount", 0),
            )

        return components

    @staticmethod
    def _build_check(
        state: dict[str, Any],
        config: dict[str, Any],
        restart_count: int,
    ) -> HealthCheck:
        docker_status = state.get("Status", "unknown")
        health = state.get("Health")
        health_status = health.get("Status") if isinstance(health, dict) else None

        healthcheck = config.get("Healthcheck")
        test = healthcheck.get("Test") if isinstance(healthcheck, dict) else None
        healthcheck_configured = isinstance(test, list) and bool(test) and test[0] != "NONE"

        oom_killed = state.get("OOMKilled", False)

        if oom_killed:
            status = HealthStatus.UNHEALTHY
            message = "Container was killed due to OOM"

        elif docker_status == "running":
            if health_status == "healthy":
                status = HealthStatus.HEALTHY
                message = "Container is running and healthcheck passes"
            elif health_status == "unhealthy":
                status = HealthStatus.UNHEALTHY
                message = "Container healthcheck is failing"
            elif health_status == "starting":
                status = HealthStatus.DEGRADED
                message = "Container healthcheck is starting"
            else:
                status = HealthStatus.UNKNOWN
                message = "Container is running without a healthcheck result"

        elif docker_status in ("restarting", "paused"):
            status = HealthStatus.DEGRADED
            message = f"Container is {docker_status}"

        elif docker_status in ("exited", "dead", "created", "removing"):
            status = HealthStatus.UNHEALTHY
            message = f"Container is {docker_status}"

        else:
            status = HealthStatus.UNKNOWN
            message = f"Unknown Docker container state: {docker_status}"

        return HealthCheck(
            status=status,
            message=message,
            details={
                "docker_status": docker_status,
                "health_status": health_status,
                "healthcheck_configured": healthcheck_configured,
                "restart_count": restart_count,
                "oom_killed": oom_killed,
            },
        )
