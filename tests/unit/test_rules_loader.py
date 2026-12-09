import pytest

from sentinelops.core.rules_loader import (
    DetectionRulesLoader,
    RulesLoaderError,
)
from sentinelops.ml.engine import AnomalyDetectionEngine
from sentinelops.models.anomaly import (
    AnomalySeverity,
)
from sentinelops.models.metrics import (
    ContainerMetrics,
    MetricsSnapshot,
    ServiceMetrics,
)


def test_loads_default_detection_rules():
    rules = DetectionRulesLoader().load()

    assert len(rules.threshold_rules) == 4
    assert len(rules.zscore_rules) == 2
    assert len(rules.ewma_rules) == 2
    assert len(rules.isolation_forest_rules) == 2


def test_engine_uses_loaded_threshold_rules():
    rules = DetectionRulesLoader().load()

    engine = AnomalyDetectionEngine(
        threshold_rules=rules.threshold_rules,
        zscore_rules=rules.zscore_rules,
        ewma_rules=rules.ewma_rules,
        isolation_forest_rules=rules.isolation_forest_rules,
    )

    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=95.0,
                memory_usage_bytes=19_200_000,
                memory_limit_bytes=20_000_000,
            )
        },
        services={
            "frontend": ServiceMetrics(
                error_rate_percent=6.0,
                latency_p95_ms=3500.0,
            )
        },
    )

    anomalies = engine.detect(snapshot)

    assert len(anomalies) == 4
    assert all(a.severity == AnomalySeverity.CRITICAL for a in anomalies)


def test_memory_utilization_ratio_is_calculated():
    metrics = ContainerMetrics(
        memory_usage_bytes=80,
        memory_limit_bytes=100,
    )

    assert metrics.memory_utilization_ratio == pytest.approx(0.8)
    assert metrics.model_dump()["memory_utilization_ratio"] == pytest.approx(0.8)


def test_memory_ratio_is_none_when_limit_is_unavailable():
    metrics = ContainerMetrics(memory_usage_bytes=80)

    assert metrics.memory_utilization_ratio is None


def test_memory_ratio_is_none_when_limit_is_zero():
    metrics = ContainerMetrics(
        memory_usage_bytes=80,
        memory_limit_bytes=0,
    )

    assert metrics.memory_utilization_ratio is None


def test_loader_rejects_invalid_threshold_order(tmp_path):
    path = tmp_path / "invalid.toml"
    path.write_text(
        """
        [[threshold_rules]]
        resource_type = "container"
        metric_name = "cpu_utilization_percent"
        warning_threshold = 90.0
        critical_threshold = 70.0
        operator = "greater_than"
        enabled = true
        """
    )

    with pytest.raises(RulesLoaderError):
        DetectionRulesLoader(path).load()


def test_loader_rejects_unknown_configuration_fields(tmp_path):
    path = tmp_path / "invalid.toml"
    path.write_text("unexpected_key = true\n")

    with pytest.raises(RulesLoaderError):
        DetectionRulesLoader(path).load()


def test_loader_reports_missing_file(tmp_path):
    missing_path = tmp_path / "missing.toml"

    with pytest.raises(RulesLoaderError):
        DetectionRulesLoader(missing_path).load()
