from sentinelops.diagnostics.analyzer import DiagnosticCandidate
from sentinelops.models.diagnosis import (
    DiagnosticConfidence,
    DiagnosticEvidence,
    DiagnosticEvidenceSource,
    IncidentHypothesis,
)


class DiagnosticConfidenceEvaluator:
    """Evaluate hypotheses using explicit, detector-aware evidence rules."""

    MEMORY_METRICS = {
        "memory_utilization_ratio",
        "memory_usage_bytes",
    }
    STATISTICAL_METHODS = {"z_score", "ewma", "isolation_forest"}
    CPU_METRICS = {"cpu_utilization_percent"}
    ERROR_METRICS = {"error_rate_percent"}
    LATENCY_METRICS = {"latency_p95_ms"}

    def evaluate(
        self,
        candidates: list[DiagnosticCandidate],
    ) -> list[IncidentHypothesis]:
        return [
            self._evaluate_candidate(candidate)
            for candidate in candidates
        ]

    def _evaluate_candidate(
        self,
        candidate: DiagnosticCandidate,
    ) -> IncidentHypothesis:
        if not candidate.evidence:
            raise ValueError(
                f"Candidate {candidate.code!r} has no diagnostic evidence."
            )

        classified_evidence = [
            self._classify_evidence(candidate.code, evidence)
            for evidence in candidate.evidence
        ]

        confidence = self._determine_confidence(
            candidate.code,
            classified_evidence,
        )

        return IncidentHypothesis(
            code=candidate.code,
            title=candidate.title,
            summary=candidate.summary,
            confidence=confidence,
            affected_resources=list(candidate.affected_resources),
            anomaly_ids=list(candidate.anomaly_ids),
            evidence=classified_evidence,
            missing_information=list(candidate.missing_information),
            recommended_checks=list(candidate.recommended_checks),
        )

    def _classify_evidence(
        self,
        hypothesis_code: str,
        evidence: DiagnosticEvidence,
    ) -> DiagnosticEvidence:
        supports: bool | None = None

        if evidence.source == DiagnosticEvidenceSource.ANOMALY:
            metric_name = evidence.metric_name
            method = evidence.details.get("detection_method")

            if hypothesis_code == "MEMORY_PRESSURE":
                supports = (
                    metric_name in self.MEMORY_METRICS
                    and method == "threshold"
                )

            elif hypothesis_code == "MEMORY_USAGE_ANOMALY":
                supports = (
                    metric_name in self.MEMORY_METRICS
                    and method in self.STATISTICAL_METHODS
                )

            elif hypothesis_code == "CPU_PRESSURE":
                supports = metric_name in self.CPU_METRICS

            elif hypothesis_code == "SERVICE_DEGRADATION":
                supports = metric_name in (
                    self.ERROR_METRICS | self.LATENCY_METRICS
                )

            elif hypothesis_code == "UNCLASSIFIED_ANOMALY":
                supports = True

        elif evidence.source == DiagnosticEvidenceSource.HEALTH:
            if (
                hypothesis_code == "MEMORY_PRESSURE"
                and evidence.details.get("oom_killed") is True
            ):
                supports = True

            elif hypothesis_code == "CONTAINER_HEALTH_DEGRADATION":
                supports = evidence.details.get("health_status") in {
                    "unhealthy",
                    "degraded",
                }

        return evidence.model_copy(
            update={"supports_hypothesis": supports}
        )

    def _determine_confidence(
        self,
        hypothesis_code: str,
        evidence: list[DiagnosticEvidence],
    ) -> DiagnosticConfidence:
        supporting = [
            item for item in evidence
            if item.supports_hypothesis is True
        ]

        if hypothesis_code == "MEMORY_PRESSURE":
            has_threshold_anomaly = any(
                item.source == DiagnosticEvidenceSource.ANOMALY
                and item.metric_name in self.MEMORY_METRICS
                and item.details.get("detection_method") == "threshold"
                for item in supporting
            )

            has_oom_event = any(
                item.source == DiagnosticEvidenceSource.HEALTH
                and item.details.get("oom_killed") is True
                for item in supporting
            )

            if has_threshold_anomaly and has_oom_event:
                return DiagnosticConfidence.HIGH

            if has_threshold_anomaly or has_oom_event:
                return DiagnosticConfidence.MEDIUM

        elif hypothesis_code == "MEMORY_USAGE_ANOMALY":
            if supporting:
                # Confidence concerns the unusual pattern, not memory pressure.
                return DiagnosticConfidence.MEDIUM

        elif hypothesis_code == "CPU_PRESSURE":
            if supporting:
                return DiagnosticConfidence.MEDIUM

        elif hypothesis_code == "SERVICE_DEGRADATION":
            has_error_anomaly = any(
                item.metric_name in self.ERROR_METRICS
                for item in supporting
            )
            has_latency_anomaly = any(
                item.metric_name in self.LATENCY_METRICS
                for item in supporting
            )

            if has_error_anomaly and has_latency_anomaly:
                return DiagnosticConfidence.HIGH

            if has_error_anomaly or has_latency_anomaly:
                return DiagnosticConfidence.MEDIUM

        elif hypothesis_code == "CONTAINER_HEALTH_DEGRADATION":
            has_unhealthy_status = any(
                item.source == DiagnosticEvidenceSource.HEALTH
                and item.details.get("health_status") == "unhealthy"
                for item in supporting
            )

            if has_unhealthy_status:
                return DiagnosticConfidence.MEDIUM

        return DiagnosticConfidence.LOW
