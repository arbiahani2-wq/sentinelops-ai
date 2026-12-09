from unittest.mock import AsyncMock, Mock

import pytest

from sentinelops.agents.anomaly_detector import (
    AnomalyDetectorAgent,
    AnomalyDetectorAgentError,
)
from sentinelops.collectors.metrics import MetricsCollector, MetricsCollectorError
from sentinelops.ml.engine import AnomalyDetectionEngine, DetectionExecution
from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.metrics import ContainerMetrics, MetricsSnapshot


def make_snapshot():
    return MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=95.0),
        }
    )


def make_anomaly():
    return Anomaly(
        resource_type=ResourceType.CONTAINER,
        resource_name="checkout",
        metric_name="cpu_utilization_percent",
        observed_value=95.0,
        detection_method=DetectionMethod.THRESHOLD,
        severity=AnomalySeverity.CRITICAL,
        message="CPU utilization exceeds the critical threshold.",
    )


def make_execution(anomalies=None):
    return DetectionExecution(
        anomalies=anomalies or [],
        detector_statuses={
            "threshold": "success",
            "z_score": "success",
            "ewma": "success",
            "isolation_forest": "success",
        },
        detector_errors={},
    )


@pytest.mark.asyncio
async def test_agent_collects_metrics_and_returns_detection_report():
    snapshot = make_snapshot()
    anomaly = make_anomaly()

    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=snapshot)

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.return_value = make_execution([anomaly])

    agent = AnomalyDetectorAgent(collector, engine)
    report = await agent.run()

    collector.collect.assert_awaited_once_with()
    engine.detect_with_status.assert_called_once_with(snapshot, None)

    assert report.agent_name == "anomaly_detector"
    assert report.anomalies == [anomaly]
    assert report.anomaly_count == 1
    assert report.has_anomalies is True
    assert report.execution_status == "degraded"
    assert report.history_status == "not_configured"


@pytest.mark.asyncio
async def test_agent_returns_report_when_no_anomaly_is_found():
    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=make_snapshot())

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.return_value = make_execution()

    report = await AnomalyDetectorAgent(collector, engine).run()

    assert report.anomalies == []
    assert report.anomaly_count == 0
    assert report.has_anomalies is False


@pytest.mark.asyncio
async def test_agent_forwards_optional_history_to_detection_engine():
    snapshot = make_snapshot()
    history = {
        (ResourceType.CONTAINER, "checkout", "cpu_utilization_percent"): [10.0, 10.1, 9.9, 10.0]
    }

    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=snapshot)

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.return_value = make_execution()

    report = await AnomalyDetectorAgent(collector, engine, history=history).run()

    engine.detect_with_status.assert_called_once_with(snapshot, history)
    assert report.history_status == "available"
    assert report.history_series_count == 1
    assert report.history_sample_count == 4


@pytest.mark.asyncio
async def test_agent_wraps_metrics_collection_errors():
    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(side_effect=MetricsCollectorError("Prometheus unavailable"))

    engine = Mock(spec=AnomalyDetectionEngine)

    with pytest.raises(AnomalyDetectorAgentError) as exc_info:
        await AnomalyDetectorAgent(collector, engine).run()

    assert exc_info.value.stage == "metrics_collection"
    assert isinstance(exc_info.value.__cause__, MetricsCollectorError)
    engine.detect_with_status.assert_not_called()


@pytest.mark.asyncio
async def test_agent_wraps_unexpected_detection_engine_errors():
    collector = Mock(spec=MetricsCollector)
    collector.collect = AsyncMock(return_value=make_snapshot())

    engine = Mock(spec=AnomalyDetectionEngine)
    engine.detect_with_status.side_effect = RuntimeError("Unexpected engine failure")

    with pytest.raises(AnomalyDetectorAgentError) as exc_info:
        await AnomalyDetectorAgent(collector, engine).run()

    assert exc_info.value.stage == "anomaly_detection"
    assert isinstance(exc_info.value.__cause__, RuntimeError)
