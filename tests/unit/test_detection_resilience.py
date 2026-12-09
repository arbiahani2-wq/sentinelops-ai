from unittest.mock import Mock

from sentinelops.ml.engine import AnomalyDetectionEngine
from sentinelops.ml.zscore import ZScoreDetector
from sentinelops.models.anomaly import (
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import (
    EWMARule,
    IsolationForestRule,
    ThresholdRule,
    ZScoreRule,
)
from sentinelops.models.metrics import ContainerMetrics, MetricsSnapshot


def _make_enabled_engine():
    resource_type = ResourceType.CONTAINER
    metric_name = "cpu_utilization_percent"

    return AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=resource_type,
                metric_name=metric_name,
                warning_threshold=70.0,
                critical_threshold=90.0,
            )
        ],
        zscore_rules=[
            ZScoreRule(
                resource_type=resource_type,
                metric_name=metric_name,
                enabled=True,
            )
        ],
        ewma_rules=[
            EWMARule(
                resource_type=resource_type,
                metric_name=metric_name,
                enabled=True,
            )
        ],
        isolation_forest_rules=[
            IsolationForestRule(
                resource_type=resource_type,
                metric_name=metric_name,
                enabled=True,
            )
        ],
    )


def test_engine_continues_when_one_detector_fails():
    engine = _make_enabled_engine()

    engine._threshold_detector.detect = Mock(side_effect=RuntimeError("Threshold failure"))
    engine._zscore_detector.detect = Mock(return_value=[])
    engine._ewma_detector.detect = Mock(return_value=[])
    engine._isolation_forest_detector.detect = Mock(return_value=[])

    history = {(ResourceType.CONTAINER, "checkout", "cpu_utilization_percent"): [1.0]}

    result = engine.detect_with_status(MetricsSnapshot(), history)

    assert result.detector_statuses["threshold"] == "failed"
    assert result.detector_statuses["z_score"] == "success"
    assert result.detector_statuses["ewma"] == "success"
    assert result.detector_statuses["isolation_forest"] == "success"
    assert "Threshold failure" in result.detector_errors["threshold"]


def test_engine_skips_statistical_detectors_without_history():
    engine = _make_enabled_engine()

    result = engine.detect_with_status(MetricsSnapshot(), None)

    assert result.detector_statuses == {
        "threshold": "success",
        "z_score": "skipped_no_history",
        "ewma": "skipped_no_history",
        "isolation_forest": "skipped_no_history",
    }


def test_zscore_ignores_invalid_history_samples():
    detector = ZScoreDetector(
        [
            ZScoreRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
                min_samples=10,
                z_score_threshold=3.0,
            )
        ]
    )

    snapshot = MetricsSnapshot(
        containers={"checkout": ContainerMetrics(cpu_utilization_percent=20.0)}
    )

    history = {
        (ResourceType.CONTAINER, "checkout", "cpu_utilization_percent"): [
            10.0,
            10.1,
            9.9,
            10.0,
            10.1,
            9.9,
            10.0,
            10.1,
            9.9,
            10.0,
            "invalid",
            None,
            float("nan"),
        ]
    }

    anomalies = detector.detect(snapshot, history)

    assert len(anomalies) == 1
    assert anomalies[0].detection_method == DetectionMethod.Z_SCORE
    assert anomalies[0].severity == AnomalySeverity.MEDIUM
