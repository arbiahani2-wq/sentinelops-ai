from sentinelops.ml.engine import AnomalyDetectionEngine
from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import (
    EWMARule,
    IsolationForestRule,
    ThresholdRule,
    ZScoreRule,
)
from sentinelops.models.metrics import ContainerMetrics, MetricsSnapshot

RESOURCE = ResourceType.CONTAINER
METRIC = "cpu_utilization_percent"
HISTORY_KEY = (RESOURCE, "checkout", METRIC)


def make_engine():
    return AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=RESOURCE,
                metric_name=METRIC,
                warning_threshold=70.0,
                critical_threshold=90.0,
            )
        ],
        zscore_rules=[
            ZScoreRule(
                resource_type=RESOURCE,
                metric_name=METRIC,
            )
        ],
        ewma_rules=[
            EWMARule(
                resource_type=RESOURCE,
                metric_name=METRIC,
                enabled=False,
            )
        ],
        isolation_forest_rules=[
            IsolationForestRule(
                resource_type=RESOURCE,
                metric_name=METRIC,
                enabled=False,
            )
        ],
    )


def make_snapshot():
    return MetricsSnapshot(containers={"checkout": ContainerMetrics(cpu_utilization_percent=10.0)})


def test_reports_disabled_detectors_correctly():
    engine = make_engine()
    history = {
        HISTORY_KEY: [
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
        ]
    }

    execution = engine.detect_with_status(make_snapshot(), history)

    assert execution.detector_statuses == {
        "threshold": "success",
        "z_score": "success",
        "ewma": "disabled",
        "isolation_forest": "disabled",
    }


def test_enabled_statistical_detector_reports_missing_history():
    execution = make_engine().detect_with_status(make_snapshot(), None)

    assert execution.detector_statuses["threshold"] == "success"
    assert execution.detector_statuses["z_score"] == "skipped_no_history"
    assert execution.detector_statuses["ewma"] == "disabled"
    assert execution.detector_statuses["isolation_forest"] == "disabled"


def test_empty_rule_configuration_reports_disabled():
    execution = AnomalyDetectionEngine().detect_with_status(make_snapshot())

    assert execution.detector_statuses == {
        "threshold": "disabled",
        "z_score": "disabled",
        "ewma": "disabled",
        "isolation_forest": "disabled",
    }
