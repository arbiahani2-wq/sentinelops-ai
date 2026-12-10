from dataclasses import dataclass
from uuid import UUID

from sentinelops.diagnostics.correlator import CorrelatedIncident
from sentinelops.models.diagnosis import (
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
)


@dataclass(frozen=True)
class DiagnosticCandidate:
    """A diagnostic hypothesis awaiting confidence evaluation."""

    code: str
    title: str
    summary: str
    affected_resources: tuple[str, ...]
    anomaly_ids: tuple[UUID, ...]
    evidence: tuple[DiagnosticEvidence, ...]
    missing_information: tuple[str, ...]
    recommended_checks: tuple[str, ...]


class DiagnosticAnalyzer:
    """Apply deterministic rules to correlated observations."""

    MEMORY_METRICS = {
        "memory_utilization_ratio",
        "memory_usage_bytes",
    }

    STATISTICAL_METHODS = {
        "z_score",
        "ewma",
        "isolation_forest",
    }

    CPU_METRICS = {"cpu_utilization_percent"}

    SERVICE_METRICS = {
        "error_rate_percent",
        "latency_p95_ms",
    }

    def analyze(
        self,
        incidents: list[CorrelatedIncident],
    ) -> list[DiagnosticCandidate]:
        candidates = []

        for incident in incidents:
            anomalies = incident.anomalies

            oom_detected = any(
                evidence.source == DiagnosticEvidenceSource.HEALTH
                and evidence.details.get("oom_killed") is True
                for evidence in incident.evidence
            )

            health_degraded = any(
                evidence.source == DiagnosticEvidenceSource.HEALTH
                and evidence.observed_value in {"unhealthy", "degraded"}
                for evidence in incident.evidence
            )

            # Separate threshold memory anomalies from statistical
            # memory anomalies.
            threshold_memory = any(
                anomaly.metric_name == "memory_utilization_ratio"
                and anomaly.detection_method.value == "threshold"
                for anomaly in anomalies
            )

            statistical_memory = any(
                anomaly.metric_name in self.MEMORY_METRICS
                and anomaly.detection_method.value in self.STATISTICAL_METHODS
                for anomaly in anomalies
            )

            # Rule 1: Memory pressure requires a threshold anomaly
            # or a Docker OOM event.
            if threshold_memory or oom_detected:
                candidates.append(
                    self._build_candidate(
                        incident,
                        code="MEMORY_PRESSURE",
                        title="Potential memory pressure",
                        summary=(
                            "A memory utilization threshold was crossed "
                            "or Docker reported an OOM event."
                        ),
                        relevant_metrics=self.MEMORY_METRICS,
                        allowed_anomaly_methods={"threshold"},
                        include_oom=True,
                        missing_information=[
                            "Memory usage trend before the event.",
                            "Container memory consumption over time.",
                        ],
                        recommended_checks=[
                            "Inspect container memory metrics over time.",
                            "Review container logs and OOM events.",
                            "Verify the configured memory limit.",
                        ],
                    )
                )

            # Rule 2: Statistical memory anomaly does not imply pressure.
            if statistical_memory:
                candidates.append(
                    self._build_candidate(
                        incident,
                        code="MEMORY_USAGE_ANOMALY",
                        title="Unusual memory utilization pattern",
                        summary=(
                            "Memory utilization differs significantly "
                            "from its historical baseline. This alone "
                            "does not establish memory pressure."
                        ),
                        relevant_metrics=self.MEMORY_METRICS,
                        allowed_anomaly_methods=self.STATISTICAL_METHODS,
                        include_oom=False,
                        missing_information=[
                            "Whether the deviation affects available memory headroom.",
                            "Whether the change is persistent or temporary.",
                        ],
                        recommended_checks=[
                            "Compare current utilization with its historical baseline.",
                            "Inspect memory usage over time.",
                            "Check the container memory limit and available headroom.",
                        ],
                    )
                )

            anomaly_metrics = {
                anomaly.metric_name for anomaly in anomalies
            }

            # Rule 3: Abnormal CPU utilization.
            if anomaly_metrics & self.CPU_METRICS:
                candidates.append(
                    self._build_candidate(
                        incident,
                        code="CPU_PRESSURE",
                        title="Potential CPU pressure",
                        summary="An abnormal CPU utilization observation was detected.",
                        relevant_metrics=self.CPU_METRICS,
                        allowed_anomaly_methods=None,
                        include_oom=False,
                        missing_information=[
                            "Historical CPU utilization.",
                            "Per-process CPU consumption.",
                            "CPU throttling information.",
                        ],
                        recommended_checks=[
                            "Inspect CPU utilization over time.",
                            "Identify processes consuming CPU.",
                            "Check CPU limits and throttling.",
                        ],
                    )
                )

            # Rule 4: Application service degradation.
            if anomaly_metrics & self.SERVICE_METRICS:
                candidates.append(
                    self._build_candidate(
                        incident,
                        code="SERVICE_DEGRADATION",
                        title="Potential service degradation",
                        summary=(
                            "An abnormal HTTP latency or error-rate "
                            "observation was detected."
                        ),
                        relevant_metrics=self.SERVICE_METRICS,
                        allowed_anomaly_methods=None,
                        include_oom=False,
                        missing_information=[
                            "Request traces and error details.",
                            "Service dependency information.",
                        ],
                        recommended_checks=[
                            "Inspect HTTP error responses.",
                            "Review service traces and logs.",
                            "Examine upstream and downstream dependencies.",
                        ],
                    )
                )

            # Rule 5: Health-only or anomaly-associated container failures.
            if (
                incident.resource_type.value == "container"
                and health_degraded
                and not oom_detected
            ):
                health_evidence = tuple(
                    evidence
                    for evidence in incident.evidence
                    if evidence.source == DiagnosticEvidenceSource.HEALTH
                )

                candidates.append(
                    self._candidate_from_evidence(
                        incident,
                        code="CONTAINER_HEALTH_DEGRADATION",
                        title="Container health degradation",
                        summary=(
                            "Docker reports an unhealthy or degraded "
                            "container state."
                        ),
                        evidence=health_evidence,
                        missing_information=[
                            "Recent container lifecycle events.",
                            "Container logs explaining the health failure.",
                        ],
                        recommended_checks=[
                            "Inspect Docker healthcheck output.",
                            "Review container logs.",
                            "Check recent container restart events.",
                        ],
                    )
                )

            # Rule 6: Preserve anomalies without a matching rule.
            known_metrics = (
                self.MEMORY_METRICS
                | self.CPU_METRICS
                | self.SERVICE_METRICS
            )
            unknown_metrics = anomaly_metrics - known_metrics

            if unknown_metrics:
                unknown_evidence = tuple(
                    evidence
                    for evidence in incident.evidence
                    if evidence.source == DiagnosticEvidenceSource.ANOMALY
                    and evidence.metric_name in unknown_metrics
                )

                candidates.append(
                    self._candidate_from_evidence(
                        incident,
                        code="UNCLASSIFIED_ANOMALY",
                        title="Unclassified anomaly",
                        summary=(
                            "An anomaly was detected, but no diagnostic "
                            "rule currently covers its metric."
                        ),
                        evidence=unknown_evidence,
                        missing_information=[
                            "Diagnostic rules for the detected metric.",
                        ],
                        recommended_checks=[
                            "Inspect the metric definition and its meaning.",
                            "Review the resource context.",
                        ],
                    )
                )

        return candidates

    @staticmethod
    def _build_candidate(
        incident: CorrelatedIncident,
        code: str,
        title: str,
        summary: str,
        relevant_metrics: set[str],
        allowed_anomaly_methods: set[str] | None,
        include_oom: bool,
        missing_information: list[str],
        recommended_checks: list[str],
    ) -> DiagnosticCandidate:
        selected_evidence = []

        for evidence in incident.evidence:
            if evidence.source == DiagnosticEvidenceSource.ANOMALY:
                if evidence.metric_name not in relevant_metrics:
                    continue

                method = evidence.details.get("detection_method")
                if (
                    allowed_anomaly_methods is not None
                    and method not in allowed_anomaly_methods
                ):
                    continue

                selected_evidence.append(evidence)

            elif evidence.source == DiagnosticEvidenceSource.METRIC:
                if evidence.metric_name in relevant_metrics:
                    selected_evidence.append(evidence)

            elif (
                include_oom
                and evidence.source == DiagnosticEvidenceSource.HEALTH
                and evidence.details.get("oom_killed") is True
            ):
                selected_evidence.append(evidence)

        return DiagnosticAnalyzer._candidate_from_evidence(
            incident,
            code=code,
            title=title,
            summary=summary,
            evidence=tuple(selected_evidence),
            missing_information=missing_information,
            recommended_checks=recommended_checks,
        )

    @staticmethod
    def _candidate_from_evidence(
        incident: CorrelatedIncident,
        code: str,
        title: str,
        summary: str,
        evidence: tuple[DiagnosticEvidence, ...],
        missing_information: list[str],
        recommended_checks: list[str],
    ) -> DiagnosticCandidate:
        anomaly_ids = tuple(
            dict.fromkeys(
                item.anomaly_id
                for item in evidence
                if item.anomaly_id is not None
            )
        )

        return DiagnosticCandidate(
            code=code,
            title=title,
            summary=summary,
            affected_resources=(
                f"{incident.resource_type.value}:{incident.resource_name}",
            ),
            anomaly_ids=anomaly_ids,
            evidence=evidence,
            missing_information=tuple(missing_information),
            recommended_checks=tuple(recommended_checks),
        )
