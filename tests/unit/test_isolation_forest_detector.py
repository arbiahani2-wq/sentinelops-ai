from sentinelops.ml.isolation_forest import IsolationForestDetector
from sentinelops.models.anomaly import (
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import IsolationForestRule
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

NORMAL_HISTORY = [
    10,
    11,
    9,
    10,
    10,
    11,
    9,
    10,
    10,
    10,
    11,
    9,
    10,
    10,
    11,
    9,
    10,
    10,
    10,
    11,
]


def make_snapshot(value):
    return MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=value,
            )
        }
    )


def make_rule(**kwargs):
    return IsolationForestRule(
        resource_type=ResourceType.CONTAINER,
        metric_name="cpu_utilization_percent",
        **kwargs,
    )


def test_detects_positive_outlier():
    detector = IsolationForestDetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(100.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert len(anomalies) == 1
    assert anomalies[0].severity == AnomalySeverity.MEDIUM
    assert anomalies[0].observed_value == 100.0


def test_detects_negative_outlier():
    history = [100 + (i % 3) for i in range(20)]
    detector = IsolationForestDetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(0.0),
        {HISTORY_KEY: history},
    )

    assert len(anomalies) == 1
    assert anomalies[0].observed_value == 0.0


def test_does_not_detect_normal_value():
    detector = IsolationForestDetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(10.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []


def test_skips_insufficient_history():
    detector = IsolationForestDetector([make_rule()])

    anomalies = detector.detect(
        make_snapshot(100.0),
        {HISTORY_KEY: NORMAL_HISTORY[:5]},
    )

    assert anomalies == []


def test_skips_missing_history():
    detector = IsolationForestDetector([make_rule()])

    anomalies = detector.detect(make_snapshot(100.0), {})

    assert anomalies == []


def test_skips_disabled_rule():
    detector = IsolationForestDetector([make_rule(enabled=False)])

    anomalies = detector.detect(
        make_snapshot(100.0),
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
    detector = IsolationForestDetector([make_rule()])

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
            "frontend": ServiceMetrics(latency_p95_ms=1000.0),
        }
    )

    history = {
        key: [
            100,
            110,
            90,
            100,
            105,
            95,
            100,
            110,
            90,
            100,
            105,
            95,
            100,
            110,
            90,
            100,
            105,
            95,
            100,
            110,
        ]
    }

    rule = IsolationForestRule(
        resource_type=ResourceType.SERVICE,
        metric_name="latency_p95_ms",
    )

    anomalies = IsolationForestDetector([rule]).detect(snapshot, history)

    assert len(anomalies) == 1
    assert anomalies[0].resource_name == "frontend"
    assert anomalies[0].resource_type == ResourceType.SERVICE


def test_ignores_invalid_history_samples():
    detector = IsolationForestDetector([make_rule()])

    history = {HISTORY_KEY: NORMAL_HISTORY + ["invalid", float("nan"), float("inf")]}

    anomalies = detector.detect(
        make_snapshot(100.0),
        history,
    )

    assert len(anomalies) == 1


def test_anomaly_contains_detection_metadata():
    detector = IsolationForestDetector([make_rule()])

    anomaly = detector.detect(
        make_snapshot(100.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )[0]

    assert anomaly.detection_method == DetectionMethod.ISOLATION_FOREST
    assert anomaly.resource_type == ResourceType.CONTAINER
    assert anomaly.resource_name == "checkout"
    assert anomaly.metric_name == "cpu_utilization_percent"
    assert anomaly.expected_value is not None
    assert anomaly.score is not None
    assert anomaly.message


def test_supports_multiple_containers():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=100.0),
            "frontend": ContainerMetrics(cpu_utilization_percent=10.0),
        }
    )

    history = {
        (
            ResourceType.CONTAINER,
            "checkout",
            "cpu_utilization_percent",
        ): NORMAL_HISTORY,
        (
            ResourceType.CONTAINER,
            "frontend",
            "cpu_utilization_percent",
        ): NORMAL_HISTORY,
    }

    anomalies = IsolationForestDetector([make_rule()]).detect(
        snapshot,
        history,
    )

    assert len(anomalies) == 1
    assert anomalies[0].resource_name == "checkout"


def test_ignores_negative_outlier_when_direction_is_increase():
    detector = IsolationForestDetector([make_rule(direction="increase")])

    anomalies = detector.detect(
        make_snapshot(0.0),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    assert anomalies == []
