from sentinelops.ml.ewma import EWMADetector
from sentinelops.models.anomaly import (
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import EWMARule
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)

HISTORY_KEY = (
    ResourceType.CONTAINER,
    "checkout",
    "cpu_utilization_ratio",
)

NORMAL_HISTORY = [10, 11, 9, 10, 10, 11, 9, 10, 10, 10]


def make_snapshot(value):
    return MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_ratio=value,
            )
        }
    )


def make_rule(**kwargs):
    return EWMARule(
        resource_type=ResourceType.CONTAINER,
        metric_name="cpu_utilization_ratio",
        **kwargs,
    )


def test_detects_positive_anomaly():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(15.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1
    anomaly = anomalies[0]

    assert anomaly.severity == AnomalySeverity.HIGH
    assert anomaly.detection_method == DetectionMethod.EWMA
    assert anomaly.observed_value == 15.0
    assert anomaly.score > 3.0


def test_detects_negative_anomaly():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(5.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1
    assert anomalies[0].score > 3.0
    assert anomalies[0].threshold_value < anomalies[0].expected_value


def test_does_not_detect_normal_value():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(10.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_skips_insufficient_history():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(15.0),
        {HISTORY_KEY: NORMAL_HISTORY[:5]},
    )

    assert anomalies == []


def test_skips_zero_variance_history():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(15.0),
        {HISTORY_KEY: [10.0] * 10},
    )

    assert anomalies == []


def test_skips_missing_history():
    detector = EWMADetector([make_rule()])

    anomalies = detector.detect(make_snapshot(15.0), {})

    assert anomalies == []


def test_skips_disabled_rule():
    detector = EWMADetector([make_rule(enabled=False)])

    anomalies = detector.detect(
        make_snapshot(15.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_skips_missing_metric():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_ratio=None,
            )
        }
    )
    detector = EWMADetector([make_rule()])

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
    rule = EWMARule(
        resource_type=ResourceType.SERVICE,
        metric_name="latency_p95_ms",
    )

    anomalies = EWMADetector([rule]).detect(snapshot, history)

    assert len(anomalies) == 1
    assert anomalies[0].resource_name == "frontend"
    assert anomalies[0].resource_type == ResourceType.SERVICE


def test_ignores_invalid_history_samples():
    detector = EWMADetector([make_rule()])
    history = {HISTORY_KEY: NORMAL_HISTORY + ["invalid", float("nan"), float("inf")]}

    anomalies = detector.detect(make_snapshot(15.0), history)

    assert len(anomalies) == 1
    assert anomalies[0].score > 3.0


def test_uses_configured_alpha():
    detector = EWMADetector([make_rule(alpha=0.8, deviation_threshold=2.0)])

    anomalies = detector.detect(
        make_snapshot(15.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1
    assert anomalies[0].detection_method == DetectionMethod.EWMA
