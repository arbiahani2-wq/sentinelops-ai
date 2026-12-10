from dataclasses import dataclass

from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.anomaly import Anomaly, ResourceType
from sentinelops.models.diagnosis import (
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
)
from sentinelops.models.health import HealthSnapshot, HealthStatus
from sentinelops.models.metrics import MetricsSnapshot


@dataclass(frozen=True)
class CorrelatedIncident:
    """Anomalies and observations associated with one resource."""

    resource_type: ResourceType
    resource_name: str
    anomalies: tuple[Anomaly, ...]
    evidence: tuple[DiagnosticEvidence, ...]


class AnomalyCorrelator:
    """Group anomalies and enrich them with matching observations."""

    def correlate(
        self,
        report: AnomalyDetectionReport,
        health: HealthSnapshot | None = None,
    ) -> list[CorrelatedIncident]:
        grouped: dict[tuple[ResourceType, str], list[Anomaly]] = {}

        # 1. Group anomalies by resource.
        for anomaly in report.anomalies:
            key = (anomaly.resource_type, anomaly.resource_name)
            grouped.setdefault(key, []).append(anomaly)

        # 2. Include unhealthy/degraded Docker containers even without
        # an anomaly from Agent 1.
        if health is not None:
            for component_name, check in health.components.items():
                if not component_name.startswith("container:"):
                    continue

                if check.status not in {
                    HealthStatus.UNHEALTHY,
                    HealthStatus.DEGRADED,
                }:
                    continue

                resource_name = component_name.removeprefix("container:")
                if resource_name:
                    key = (ResourceType.CONTAINER, resource_name)
                    grouped.setdefault(key, [])

        incidents = []

        for (resource_type, resource_name), anomalies in sorted(
            grouped.items(),
            key=lambda item: (item[0][0].value, item[0][1]),
        ):
            evidence = [
                self._anomaly_evidence(anomaly)
                for anomaly in anomalies
            ]

            evidence.extend(
                self._collect_metric_evidence(
                    report.metrics_snapshot,
                    resource_type,
                    resource_name,
                )
            )

            if health is not None:
                evidence.extend(
                    self._collect_health_evidence(
                        health,
                        resource_type,
                        resource_name,
                    )
                )

            incidents.append(
                CorrelatedIncident(
                    resource_type=resource_type,
                    resource_name=resource_name,
                    anomalies=tuple(anomalies),
                    evidence=tuple(evidence),
                )
            )

        return incidents

    @staticmethod
    def _anomaly_evidence(anomaly: Anomaly) -> DiagnosticEvidence:
        return DiagnosticEvidence(
            source=DiagnosticEvidenceSource.ANOMALY,
            description=anomaly.message,
            resource_type=anomaly.resource_type,
            resource_name=anomaly.resource_name,
            metric_name=anomaly.metric_name,
            anomaly_id=anomaly.anomaly_id,
            observed_value=anomaly.observed_value,
            details={
                "severity": anomaly.severity.value,
                "detection_method": anomaly.detection_method.value,
                "expected_value": anomaly.expected_value,
                "threshold_value": anomaly.threshold_value,
                "score": anomaly.score,
            },
        )

    @classmethod
    def _collect_metric_evidence(
        cls,
        snapshot: MetricsSnapshot,
        resource_type: ResourceType,
        resource_name: str,
    ) -> list[DiagnosticEvidence]:
        evidence = []

        if resource_type == ResourceType.CONTAINER:
            metrics = snapshot.containers.get(resource_name)

            if metrics is None:
                return evidence

            cls._append_metric(
                evidence, resource_type, resource_name,
                "cpu_utilization_percent",
                metrics.cpu_utilization_percent, "%",
            )
            cls._append_metric(
                evidence, resource_type, resource_name,
                "memory_usage_bytes",
                metrics.memory_usage_bytes, "bytes",
            )
            cls._append_metric(
                evidence, resource_type, resource_name,
                "memory_limit_bytes",
                metrics.memory_limit_bytes, "bytes",
            )
            cls._append_metric(
                evidence, resource_type, resource_name,
                "memory_utilization_ratio",
                metrics.memory_utilization_ratio, "ratio",
            )

        elif resource_type == ResourceType.SERVICE:
            metrics = snapshot.services.get(resource_name)

            if metrics is None:
                return evidence

            cls._append_metric(
                evidence, resource_type, resource_name,
                "request_rate_per_second",
                metrics.request_rate_per_second, "requests/second",
            )
            cls._append_metric(
                evidence, resource_type, resource_name,
                "error_rate_percent",
                metrics.error_rate_percent, "%",
            )
            cls._append_metric(
                evidence, resource_type, resource_name,
                "latency_p95_ms",
                metrics.latency_p95_ms, "ms",
            )

        return evidence

    @staticmethod
    def _append_metric(
        evidence: list[DiagnosticEvidence],
        resource_type: ResourceType,
        resource_name: str,
        metric_name: str,
        value: float | None,
        unit: str,
    ) -> None:
        if value is None:
            return

        if metric_name == "memory_utilization_ratio":
            description = (
                f"Current {metric_name}: {value:.4f} "
                f"({value * 100:.2f}%)."
            )
        else:
            description = f"Current {metric_name}: {value:g} {unit}."

        evidence.append(
            DiagnosticEvidence(
                source=DiagnosticEvidenceSource.METRIC,
                description=description,
                resource_type=resource_type,
                resource_name=resource_name,
                metric_name=metric_name,
                observed_value=value,
                details={"unit": unit},
            )
        )

    @staticmethod
    def _collect_health_evidence(
        health: HealthSnapshot,
        resource_type: ResourceType,
        resource_name: str,
    ) -> list[DiagnosticEvidence]:
        if resource_type != ResourceType.CONTAINER:
            return []

        component_name = f"container:{resource_name}"
        check = health.components.get(component_name)

        if check is None:
            return []

        details = {
            **check.details,
            "health_status": check.status.value,
        }

        return [
            DiagnosticEvidence(
                source=DiagnosticEvidenceSource.HEALTH,
                description=(
                    check.message
                    or f"Container health status: {check.status.value}"
                ),
                resource_type=resource_type,
                resource_name=resource_name,
                observed_value=check.status.value,
                details=details,
            )
        ]
