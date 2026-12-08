import asyncio
import math
from typing import Any, Protocol

from sentinelops.models.health import (
    HealthCheck,
    HealthSnapshot,
    HealthStatus,
)


class PrometheusHealthClient(Protocol):
    async def query(self, expression: str) -> dict[str, Any]: ...


class DockerHealthProvider(Protocol):
    def collect(self) -> dict[str, HealthCheck]: ...


class HealthEngine:
    TARGETS_QUERY = "up"

    def __init__(
        self,
        client: PrometheusHealthClient,
        docker_collector: DockerHealthProvider | None = None,
    ) -> None:
        self._client = client
        self._docker_collector = docker_collector

    async def collect(self) -> HealthSnapshot:
        components: dict[str, HealthCheck] = {}

        # 1. Collect Prometheus health and scrape targets.
        try:
            response = await self._client.query(self.TARGETS_QUERY)
            targets = self._extract_targets(response)

            prometheus_status = HealthStatus.HEALTHY if targets else HealthStatus.DEGRADED

            components["prometheus"] = HealthCheck(
                status=prometheus_status,
                message=(
                    "Prometheus API is reachable"
                    if targets
                    else "Prometheus is reachable but returned no targets"
                ),
                details={"targets_total": len(targets)},
            )

            for target in targets:
                job = target["job"]
                instance = target["instance"]
                is_up = target["up"] == 1.0

                component_name = f"target:{job}:{instance}"

                components[component_name] = HealthCheck(
                    status=(HealthStatus.HEALTHY if is_up else HealthStatus.UNHEALTHY),
                    message=("Scrape target is up" if is_up else "Scrape target is down"),
                    details={
                        "job": job,
                        "instance": instance,
                        "up": target["up"],
                    },
                )

        except Exception as exc:
            components["prometheus"] = HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message=f"Prometheus health check failed: {exc}",
            )

        # 2. Collect Docker health without blocking the async event loop.
        if self._docker_collector is not None:
            try:
                docker_components = await asyncio.to_thread(self._docker_collector.collect)
                components.update(docker_components)

            except Exception as exc:
                components["docker"] = HealthCheck(
                    status=HealthStatus.UNKNOWN,
                    message=f"Docker health collection failed: {exc}",
                )

        # 3. Calculate the overall health status.
        overall_status = self._calculate_overall_status(components)

        return HealthSnapshot(
            overall_status=overall_status,
            components=components,
        )

    @staticmethod
    def _calculate_overall_status(
        components: dict[str, HealthCheck],
    ) -> HealthStatus:
        statuses = [check.status for check in components.values()]

        if not statuses:
            return HealthStatus.UNKNOWN

        if HealthStatus.UNHEALTHY in statuses:
            return HealthStatus.UNHEALTHY

        if HealthStatus.DEGRADED in statuses:
            return HealthStatus.DEGRADED

        if HealthStatus.UNKNOWN in statuses:
            return HealthStatus.UNKNOWN

        return HealthStatus.HEALTHY

    @staticmethod
    def _extract_targets(response: dict[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(response, dict):
            raise ValueError("Invalid Prometheus response")

        results = response.get("result")

        if not isinstance(results, list):
            raise ValueError("Prometheus response has no valid result list")

        targets = []

        for index, series in enumerate(results):
            if not isinstance(series, dict):
                raise ValueError(f"Invalid target at index {index}")

            metric = series.get("metric")
            sample = series.get("value")

            if not isinstance(metric, dict):
                raise ValueError(f"Invalid target labels at index {index}")

            if not isinstance(sample, list) or len(sample) != 2:
                raise ValueError(f"Invalid target sample at index {index}")

            job = metric.get("job")
            instance = metric.get("instance")

            if not isinstance(job, str) or not job:
                raise ValueError(f"Missing job label at index {index}")

            if not isinstance(instance, str) or not instance:
                raise ValueError(f"Missing instance label at index {index}")

            try:
                up_value = float(sample[1])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid target status at index {index}") from exc

            if not math.isfinite(up_value) or up_value not in (0.0, 1.0):
                raise ValueError(f"Invalid target status at index {index}")

            targets.append(
                {
                    "job": job,
                    "instance": instance,
                    "up": up_value,
                }
            )

        return targets
