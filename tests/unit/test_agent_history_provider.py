from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest

from sentinelops.agents.anomaly_detector import AnomalyDetectorAgent
from sentinelops.collectors.history import CollectedMetricHistory, MetricSeriesQuality
from sentinelops.collectors.metrics import MetricsCollector
from sentinelops.ml.engine import AnomalyDetectionEngine, DetectionExecution
from sentinelops.models.anomaly import ResourceType
from sentinelops.models.metrics import MetricsSnapshot


@pytest.mark.asyncio
async def test_agent_collects_history_and_passes_it_to_engine():
    snapshot = MetricsSnapshot()
    history_key = (
        ResourceType.CONTAINER,
        "checkout",
        "cpu_utilization_percent",
    )
    history = CollectedMetricHistory(
        {history_key: [10.0, 10.1, 9.9]},
        {
            history_key: MetricSeriesQuality(
                sample_count=3,
                invalid_sample_count=0,
                expected_sample_count=61,
                first_sample_at=datetime.fromtimestamp(1000, UTC),
                last_sample_at=datetime.fromtimestamp(1120, UTC),
                age_seconds=12.0,
                coverage_ratio=3 / 61,
            )
        },
    )

    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=snapshot)

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.return_value = DetectionExecution(
        anomalies=[],
        detector_statuses={
            "threshold": "success",
            "z_score": "success",
            "ewma": "success",
            "isolation_forest": "success",
        },
        detector_errors={},
    )

    provider = Mock()
    provider.collect = AsyncMock(return_value=history)

    report = await AnomalyDetectorAgent(collector, engine, history_provider=provider).run()

    provider.collect.assert_awaited_once_with()
    engine.detect_with_status.assert_called_once_with(snapshot, history)
    assert report.history_status == "available"
    assert report.history_series_count == 1
    assert report.history_sample_count == 3
    assert len(report.history_series_quality) == 1
    quality = report.history_series_quality[0]
    assert quality["resource_name"] == "checkout"
    assert quality["sample_count"] == 3
    assert quality["age_seconds"] == 12.0
    assert quality["z_score_ready"] is False
    assert quality["ewma_ready"] is False
    assert quality["isolation_forest_ready"] is False


@pytest.mark.asyncio
async def test_agent_falls_back_to_threshold_when_history_collection_fails():
    snapshot = MetricsSnapshot()

    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=snapshot)

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.return_value = DetectionExecution(
        anomalies=[],
        detector_statuses={
            "threshold": "success",
            "z_score": "skipped_no_history",
            "ewma": "skipped_no_history",
            "isolation_forest": "skipped_no_history",
        },
        detector_errors={},
    )

    provider = Mock()
    provider.collect = AsyncMock(side_effect=RuntimeError("Prometheus range query failed"))

    report = await AnomalyDetectorAgent(collector, engine, history_provider=provider).run()

    engine.detect_with_status.assert_called_once_with(snapshot, None)
    assert report.history_status == "unavailable"
    assert report.execution_status == "degraded"
    assert "Prometheus range query failed" in report.history_error
    assert report.detector_statuses["threshold"] == "success"
    assert report.detector_statuses["z_score"] == "skipped_no_history"
