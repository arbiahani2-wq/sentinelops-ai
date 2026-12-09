import math

from sentinelops.ml.zscore import ZScoreDetector
from sentinelops.models.anomaly import (
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import ZScoreRule
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)

HISTORY_KEY = (
    ResourceType.CONTAINER,
    "checkout",
    "cpu_utilization_percent",
)

NORMAL_HISTORY = [10, 11, 9, 10, 10, 11, 9, 10, 10, 10]


def make_snapshot(value):
    return MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=value,
            )
        }
    )


def make_rule(**kwargs):
    return ZScoreRule(
        resource_type=ResourceType.CONTAINER,
        metric_name="cpu_utilization_percent",
        **kwargs,
    )


def test_detects_positive_anomaly():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1

    anomaly = anomalies[0]

    assert anomaly.severity == AnomalySeverity.MEDIUM
    assert anomaly.detection_method == DetectionMethod.Z_SCORE
    assert anomaly.observed_value == 15.0
    assert anomaly.expected_value == 10.0
    assert anomaly.score > 3.0


def test_detects_negative_anomaly():
    snapshot = make_snapshot(5.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1
    assert anomalies[0].score > 3.0
    assert anomalies[0].threshold_value < anomalies[0].expected_value


def test_does_not_detect_normal_value():
    snapshot = make_snapshot(11.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_skips_insufficient_history():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY[:5]},
    )

    assert anomalies == []


def test_skips_zero_variance_history():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: [10.0] * 10},
    )

    assert anomalies == []


def test_skips_missing_history():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(snapshot, {})

    assert anomalies == []


def test_skips_disabled_rule():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule(enabled=False)])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_skips_missing_metric():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=None,
            )
        }
    )
    detector = ZScoreDetector([make_rule()])

    anomalies = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_supports_service_metrics():
    key = (
        ResourceType.SERVICE,
        "frontend",
        "latency_p95_ms",
    )

    snapshot = MetricsSnapshot(
        services={
            "frontend": ServiceMetrics(latency_p95_ms=500.0),
        }
    )

    history = {key: [100, 110, 90, 100, 105, 95, 100, 110, 90, 100]}

    rule = ZScoreRule(
        resource_type=ResourceType.SERVICE,
        metric_name="latency_p95_ms",
    )

    anomalies = ZScoreDetector([rule]).detect(snapshot, history)

    assert len(anomalies) == 1
    assert anomalies[0].resource_name == "frontend"
    assert anomalies[0].resource_type == ResourceType.SERVICE


def test_boundary_matches_zscore_threshold():
    snapshot = make_snapshot(15.0)
    detector = ZScoreDetector([make_rule()])

    anomaly = detector.detect(
        snapshot,
        {HISTORY_KEY: NORMAL_HISTORY},
    )[0]

    expected_boundary = anomaly.expected_value + 3.0 * math.sqrt(4.0 / 9.0)

    assert math.isclose(
        anomaly.threshold_value,
        expected_boundary,
        rel_tol=1e-9,
    )


def test_ignores_negative_anomaly_when_direction_is_increase():
    detector = ZScoreDetector([make_rule(direction="increase")])

    anomalies = detector.detect(
        make_snapshot(5.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []
