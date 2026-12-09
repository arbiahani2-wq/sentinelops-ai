import pytest

from sentinelops.agents.anomaly_detector import AnomalyDetectorAgent
from sentinelops.core.rules_loader import DetectionRulesLoader
from sentinelops.ml.engine import AnomalyDetectionEngine
from sentinelops.models.anomaly import DetectionMethod, ResourceType
from sentinelops.models.metrics import ContainerMetrics, MetricsSnapshot


class StaticMetricsCollector:
    """Return a deterministic snapshot for agent integration testing."""

    def __init__(self, snapshot: MetricsSnapshot) -> None:
        self.snapshot = snapshot

    async def collect(self) -> MetricsSnapshot:
        return self.snapshot


@pytest.mark.asyncio
async def test_agent_runs_all_four_detectors_with_controlled_history():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=95.0,
                memory_usage_bytes=96_000_000,
                memory_limit_bytes=100_000_000,
            )
        }
    )

    history = {
        (
            ResourceType.CONTAINER,
            "checkout",
            "cpu_utilization_percent",
        ): [
            9.8,
            10.0,
            10.1,
            9.9,
            10.0,
            9.8,
            10.0,
            10.1,
            9.9,
            10.0,
            9.8,
            10.0,
            10.1,
            9.9,
            10.0,
            9.8,
            10.0,
            10.1,
            9.9,
            10.0,
        ],
        (
            ResourceType.CONTAINER,
            "checkout",
            "memory_utilization_ratio",
        ): [
            0.68,
            0.70,
            0.71,
            0.69,
            0.70,
            0.68,
            0.70,
            0.71,
            0.69,
            0.70,
            0.68,
            0.70,
            0.71,
            0.69,
            0.70,
            0.68,
            0.70,
            0.71,
            0.69,
            0.70,
        ],
    }

    rules = DetectionRulesLoader().load()

    engine = AnomalyDetectionEngine(
        threshold_rules=rules.threshold_rules,
        zscore_rules=rules.zscore_rules,
        # Explicitly enable experimental detectors for this integration test.
        # Production configuration keeps these detectors disabled.
        ewma_rules=[rule.model_copy(update={"enabled": True}) for rule in rules.ewma_rules],
        isolation_forest_rules=[
            rule.model_copy(update={"enabled": True}) for rule in rules.isolation_forest_rules
        ],
    )

    agent = AnomalyDetectorAgent(
        metrics_collector=StaticMetricsCollector(snapshot),
        detection_engine=engine,
        history=history,
    )

    report = await agent.run()

    detected_methods = {anomaly.detection_method for anomaly in report.anomalies}

    expected_methods = {
        DetectionMethod.THRESHOLD,
        DetectionMethod.Z_SCORE,
        DetectionMethod.EWMA,
        DetectionMethod.ISOLATION_FOREST,
    }

    assert expected_methods.issubset(detected_methods)

    for method in expected_methods:
        assert any(
            anomaly.detection_method == method and anomaly.resource_name == "checkout"
            for anomaly in report.anomalies
        )
