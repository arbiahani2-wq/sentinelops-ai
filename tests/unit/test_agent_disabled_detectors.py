import pytest

from sentinelops.agents.anomaly_detector import AnomalyDetectorAgent
from sentinelops.ml.engine import DetectionExecution
from sentinelops.models.anomaly import ResourceType
from sentinelops.models.metrics import MetricsSnapshot


class FakeMetricsCollector:
    async def collect(self):
        return MetricsSnapshot()


class FakeHistoryProvider:
    async def collect(self):
        return {(ResourceType.CONTAINER, "checkout", "cpu_utilization_percent"): [10.0, 10.1, 9.9]}


class FakeDetectionEngine:
    def detect_with_status(self, snapshot, history):
        return DetectionExecution(
            anomalies=[],
            detector_statuses={
                "threshold": "success",
                "z_score": "success",
                "ewma": "disabled",
                "isolation_forest": "disabled",
            },
            detector_errors={},
        )


@pytest.mark.asyncio
async def test_disabled_detectors_do_not_degrade_agent_execution():
    agent = AnomalyDetectorAgent(
        metrics_collector=FakeMetricsCollector(),
        detection_engine=FakeDetectionEngine(),
        history_provider=FakeHistoryProvider(),
    )

    report = await agent.run()

    assert report.execution_status == "success"
    assert report.history_status == "available"
    assert report.detector_statuses["ewma"] == "disabled"
    assert report.detector_statuses["isolation_forest"] == "disabled"
