from sentinelops.ml.threshold import ThresholdDetector
from sentinelops.models.anomaly import (
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import (
    ThresholdOperator,
    ThresholdRule,
)
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)


def test_detects_warning_threshold():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=80.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert len(anomalies) == 1
    assert anomalies[0].severity == AnomalySeverity.MEDIUM
    assert anomalies[0].observed_value == 80.0
    assert anomalies[0].threshold_value == 70.0


def test_detects_critical_threshold():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=95.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert len(anomalies) == 1
    assert anomalies[0].severity == AnomalySeverity.CRITICAL
    assert anomalies[0].threshold_value == 90.0


def test_no_anomaly_below_warning_threshold():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=50.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert anomalies == []


def test_threshold_comparison_is_strict():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=70.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert anomalies == []


def test_detects_less_than_warning_threshold():
    snapshot = MetricsSnapshot(
        services={
            "payment": ServiceMetrics(error_rate_percent=2.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.SERVICE,
            metric_name="error_rate_percent",
            warning_threshold=5.0,
            critical_threshold=1.0,
            operator=ThresholdOperator.LESS_THAN,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert len(anomalies) == 1
    assert anomalies[0].severity == AnomalySeverity.MEDIUM
    assert anomalies[0].threshold_value == 5.0


def test_detects_less_than_critical_threshold():
    snapshot = MetricsSnapshot(
        services={
            "payment": ServiceMetrics(error_rate_percent=0.5),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.SERVICE,
            metric_name="error_rate_percent",
            warning_threshold=5.0,
            critical_threshold=1.0,
            operator=ThresholdOperator.LESS_THAN,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert len(anomalies) == 1
    assert anomalies[0].severity == AnomalySeverity.CRITICAL
    assert anomalies[0].threshold_value == 1.0


def test_skips_disabled_rules():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=99.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
            enabled=False,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert anomalies == []


def test_skips_missing_metrics():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=None),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert anomalies == []


def test_supports_multiple_resources():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=95.0),
            "frontend": ContainerMetrics(cpu_utilization_percent=80.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomalies = ThresholdDetector(rules).detect(snapshot)

    assert len(anomalies) == 2
    assert {anomaly.resource_name for anomaly in anomalies} == {
        "checkout",
        "frontend",
    }


def test_anomaly_contains_detection_metadata():
    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(cpu_utilization_percent=95.0),
        }
    )
    rules = [
        ThresholdRule(
            resource_type=ResourceType.CONTAINER,
            metric_name="cpu_utilization_percent",
            warning_threshold=70.0,
            critical_threshold=90.0,
        )
    ]

    anomaly = ThresholdDetector(rules).detect(snapshot)[0]

    assert anomaly.detection_method == DetectionMethod.THRESHOLD
    assert anomaly.resource_type == ResourceType.CONTAINER
    assert anomaly.resource_name == "checkout"
    assert anomaly.metric_name == "cpu_utilization_percent"
    assert anomaly.message
