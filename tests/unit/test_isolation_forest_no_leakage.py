import sentinelops.ml.isolation_forest as isolation_forest_module
from sentinelops.ml.isolation_forest import IsolationForestDetector
from sentinelops.models.anomaly import ResourceType
from sentinelops.models.detection import IsolationForestRule
from sentinelops.models.metrics import ContainerMetrics, MetricsSnapshot


def test_current_observation_is_excluded_from_training(monkeypatch):
    fitted_rows = []

    class FakeIsolationForest:
        def __init__(self, **kwargs):
            pass

        def fit(self, data):
            fitted_rows.extend([row[:] for row in data])
            return self

        def predict(self, data):
            return [-1]

        def decision_function(self, data):
            return [-0.25]

        def score_samples(self, data):
            return [-0.5 for _ in data]

    monkeypatch.setattr(
        isolation_forest_module,
        "IsolationForest",
        FakeIsolationForest,
    )

    rule = IsolationForestRule(
        resource_type=ResourceType.CONTAINER,
        metric_name="cpu_utilization_percent",
        min_samples=20,
    )

    detector = IsolationForestDetector([rule])

    historical_values = list(range(10, 30))
    current_value = 99.0

    history = {(ResourceType.CONTAINER, "checkout", "cpu_utilization_percent"): historical_values}

    snapshot = MetricsSnapshot(
        containers={
            "checkout": ContainerMetrics(
                cpu_utilization_percent=current_value,
            )
        }
    )

    anomalies = detector.detect(snapshot, history)

    assert fitted_rows == [[float(value)] for value in historical_values]
    assert [current_value] not in fitted_rows
    assert len(anomalies) == 1
