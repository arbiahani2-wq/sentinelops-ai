from datetime import UTC, datetime
from time import perf_counter
from typing import Protocol

from sentinelops.diagnostics.analyzer import DiagnosticAnalyzer
from sentinelops.diagnostics.confidence import DiagnosticConfidenceEvaluator
from sentinelops.diagnostics.correlator import AnomalyCorrelator
from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.diagnosis import DiagnosticReport
from sentinelops.models.health import HealthSnapshot


class HealthProvider(Protocol):
    """Interface expected from a health collection provider."""

    async def collect(self) -> HealthSnapshot:
        """Collect the current infrastructure health."""


class DiagnosticianAgentError(RuntimeError):
    """Raised when the Diagnostician cannot complete its analysis."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(message)


class DiagnosticianAgent:
    """Coordinate deterministic incident diagnosis."""

    name = "diagnostician"

    def __init__(
        self,
        health_provider: HealthProvider | None = None,
        correlator: AnomalyCorrelator | None = None,
        analyzer: DiagnosticAnalyzer | None = None,
        confidence_evaluator: DiagnosticConfidenceEvaluator | None = None,
    ) -> None:
        self._health_provider = health_provider
        self._correlator = (
            correlator if correlator is not None else AnomalyCorrelator()
        )
        self._analyzer = (
            analyzer if analyzer is not None else DiagnosticAnalyzer()
        )
        self._confidence_evaluator = (
            confidence_evaluator
            if confidence_evaluator is not None
            else DiagnosticConfidenceEvaluator()
        )

    async def run(
        self,
        anomaly_report: AnomalyDetectionReport,
    ) -> DiagnosticReport:
        """Diagnose anomalies and return a structured report."""

        started_at = datetime.now(UTC)
        timer_start = perf_counter()

        health_snapshot = None
        health_status = "not_configured"
        health_error = None

        # 1. Collect optional infrastructure health.
        if self._health_provider is not None:
            try:
                health_snapshot = await self._health_provider.collect()
                health_status = "available"
            except Exception as exc:
                # Diagnosis can still continue using Agent 1 data.
                health_status = "unavailable"
                health_error = f"{type(exc).__name__}: {exc}"

        # 2. Correlate observations.
        try:
            incidents = self._correlator.correlate(
                anomaly_report,
                health_snapshot,
            )

            # 3. Generate diagnostic candidates.
            candidates = self._analyzer.analyze(incidents)

            # 4. Evaluate hypotheses.
            hypotheses = self._confidence_evaluator.evaluate(candidates)

        except Exception as exc:
            raise DiagnosticianAgentError(
                stage="diagnosis",
                message="Diagnostician could not complete its analysis.",
            ) from exc

        # 5. Determine the diagnostic result.
        if hypotheses:
            diagnostic_status = "findings"
        elif not anomaly_report.anomalies:
            diagnostic_status = "no_anomalies"
        else:
            diagnostic_status = "inconclusive"

        # 6. Propagate incomplete input or unavailable health information.
        execution_status = (
            "degraded"
            if (
                anomaly_report.execution_status == "degraded"
                or health_status == "unavailable"
            )
            else "success"
        )

        completed_at = datetime.now(UTC)
        duration_ms = (perf_counter() - timer_start) * 1000

        return DiagnosticReport(
            agent_name=self.name,
            source_run_id=anomaly_report.run_id,
            execution_status=execution_status,
            diagnostic_status=diagnostic_status,
            health_status=health_status,
            health_error=health_error,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            anomaly_count=anomaly_report.anomaly_count,
            hypotheses=hypotheses,
        )
