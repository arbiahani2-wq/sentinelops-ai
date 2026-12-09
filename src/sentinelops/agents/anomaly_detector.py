import asyncio
from datetime import UTC, datetime
from time import perf_counter
from typing import Protocol

from sentinelops.collectors.metrics import MetricsCollector
from sentinelops.ml.engine import (
    AnomalyDetectionEngine,
    MetricHistory,
)
from sentinelops.models.agent import AnomalyDetectionReport


class MetricHistoryProvider(Protocol):
    async def collect(self) -> MetricHistory:
        """Return historical metric values."""


class AnomalyDetectorAgentError(RuntimeError):
    """Raised when the Anomaly Detector agent cannot complete its run."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(message)


class AnomalyDetectorAgent:
    """Collect metrics and run anomaly detectors."""

    name = "anomaly_detector"

    def __init__(
        self,
        metrics_collector: MetricsCollector,
        detection_engine: AnomalyDetectionEngine,
        history: MetricHistory | None = None,
        history_provider: MetricHistoryProvider | None = None,
    ) -> None:
        if history is not None and history_provider is not None:
            raise ValueError("Provide either static history or a history provider, not both.")

        self._metrics_collector = metrics_collector
        self._detection_engine = detection_engine
        self._history = history
        self._history_provider = history_provider

    async def run(self) -> AnomalyDetectionReport:
        started_at = datetime.now(UTC)
        timer_start = perf_counter()

        # Current metrics remain mandatory.
        try:
            snapshot = await self._metrics_collector.collect()
        except Exception as exc:
            raise AnomalyDetectorAgentError(
                stage="metrics_collection",
                message="Anomaly Detector could not collect metrics.",
            ) from exc

        history = self._history
        history_error = None
        history_quality = {}

        if self._history_provider is not None:
            try:
                history = await self._history_provider.collect()
                history_quality = getattr(history, "quality", {}) or {}
            except Exception as exc:
                # Keep running Threshold even when historical queries fail.
                history = None
                history_error = f"{type(exc).__name__}: {exc}"
                history_status = "unavailable"
            else:
                history_status = "available" if history else "empty"
        elif history is not None:
            history_status = "available" if history else "empty"
        else:
            history_status = "not_configured"

        try:
            execution = await asyncio.to_thread(
                self._detection_engine.detect_with_status,
                snapshot,
                history,
            )
        except Exception as exc:
            raise AnomalyDetectorAgentError(
                stage="anomaly_detection",
                message="Anomaly Detector could not execute its detection engine.",
            ) from exc

        effective_history = history or {}
        series_count = len(effective_history)
        sample_count = sum(len(values) for values in effective_history.values())

        detector_degraded = any(
            status not in {"success", "disabled"} for status in execution.detector_statuses.values()
        )

        execution_status = (
            "success" if history_status == "available" and not detector_degraded else "degraded"
        )

        completed_at = datetime.now(UTC)
        duration_ms = (perf_counter() - timer_start) * 1000

        # These minima match the current detection_rules.toml configuration.
        # Update them if the configured detector rules change.
        history_quality_rows = []

        for key, quality in history_quality.items():
            resource_type, resource_name, metric_name = key
            count = quality.sample_count

            history_quality_rows.append(
                {
                    "resource_type": resource_type.value,
                    "resource_name": resource_name,
                    "metric_name": metric_name,
                    "sample_count": count,
                    "invalid_sample_count": quality.invalid_sample_count,
                    "expected_sample_count": quality.expected_sample_count,
                    "coverage_ratio": quality.coverage_ratio,
                    "first_sample_at": (
                        quality.first_sample_at.isoformat()
                        if quality.first_sample_at is not None
                        else None
                    ),
                    "last_sample_at": (
                        quality.last_sample_at.isoformat()
                        if quality.last_sample_at is not None
                        else None
                    ),
                    "age_seconds": quality.age_seconds,
                    "z_score_min_samples": 10,
                    "z_score_ready": count >= 10,
                    "ewma_min_samples": 10,
                    "ewma_ready": count >= 10,
                    "isolation_forest_min_samples": 20,
                    "isolation_forest_ready": count >= 20,
                }
            )

        history_quality_rows.sort(
            key=lambda row: (
                row["resource_type"],
                row["resource_name"],
                row["metric_name"],
            )
        )

        return AnomalyDetectionReport(
            agent_name=self.name,
            execution_status=execution_status,
            history_status=history_status,
            history_error=history_error,
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            metrics_snapshot=snapshot,
            anomalies=execution.anomalies,
            history_series_count=series_count,
            history_sample_count=sample_count,
            history_series_quality=history_quality_rows,
            detector_statuses=execution.detector_statuses,
            detector_errors=execution.detector_errors,
        )
