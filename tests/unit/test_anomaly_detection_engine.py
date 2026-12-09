from sentinelops.ml.engine import AnomalyDetectionEngine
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


def make_snapshot(value=100.0):
    return MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=value,
            )
        }
    )


def test_engine_returns_empty_list_without_rules():
    engine = AnomalyDetectionEngine()

    anomalies = engine.detect(make_snapshot())

    assert anomalies == []


def test_engine_runs_threshold_detector_without_history():
    engine = AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
                warning_threshold=70.0,
                critical_threshold=90.0,
            )
        ]
    )

    anomalies = engine.detect(make_snapshot())

    assert len(anomalies) == 1
    assert anomalies[0].detection_method == DetectionMethod.THRESHOLD
    assert anomalies[0].severity == AnomalySeverity.CRITICAL


def test_engine_aggregates_all_four_detection_methods():
    engine = AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
                warning_threshold=70.0,
                critical_threshold=90.0,
            )
        ],
        zscore_rules=[
            ZScoreRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
            )
        ],
        ewma_rules=[
            EWMARule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
            )
        ],
        isolation_forest_rules=[
            IsolationForestRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
            )
        ],
    )

    anomalies = engine.detect(
        make_snapshot(),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    methods = {anomaly.detection_method for anomaly in anomalies}

    assert methods == {
        DetectionMethod.THRESHOLD,
        DetectionMethod.Z_SCORE,
        DetectionMethod.EWMA,
        DetectionMethod.ISOLATION_FOREST,
    }


def test_engine_sorts_results_deterministically():
    engine = AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
                warning_threshold=70.0,
                critical_threshold=90.0,
            )
        ],
        zscore_rules=[
            ZScoreRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
            )
        ],
    )

    anomalies = engine.detect(
        make_snapshot(),
        {HISTORY_KEY: NORMAL_HISTORY},
    )

    keys = [
        (
            anomaly.resource_type.value,
            anomaly.resource_name,
            anomaly.metric_name,
            anomaly.detection_method.value,
        )
        for anomaly in anomalies
    ]

    assert keys == sorted(keys)


def test_engine_accepts_disabled_rules():
    engine = AnomalyDetectionEngine(
        threshold_rules=[
            ThresholdRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
                warning_threshold=70.0,
                critical_threshold=90.0,
                enabled=False,
            )
        ]
    )

    anomalies = engine.detect(make_snapshot())

    assert anomalies == []


def test_engine_handles_missing_history():
    engine = AnomalyDetectionEngine(
        zscore_rules=[
            ZScoreRule(
                resource_type=ResourceType.CONTAINER,
                metric_name="cpu_utilization_percent",
            )
        ]
    )

    anomalies = engine.detect(make_snapshot())

    assert anomalies == []
