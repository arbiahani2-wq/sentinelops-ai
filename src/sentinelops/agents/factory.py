from pathlib import Path

from sentinelops.agents.anomaly_detector import AnomalyDetectorAgent
from sentinelops.agents.diagnostician import DiagnosticianAgent, HealthProvider
from sentinelops.collectors.history import PrometheusHistoryCollector
from sentinelops.collectors.metrics import MetricsCollector, PrometheusQueryClient
from sentinelops.core.rules_loader import DetectionRulesLoader
from sentinelops.ml.engine import AnomalyDetectionEngine, MetricHistory


def create_anomaly_detector_agent(
    prometheus_client: PrometheusQueryClient,
    *,
    rules_path: str | Path | None = None,
    history: MetricHistory | None = None,
    use_prometheus_history: bool = False,
    history_window_seconds: int = 3600,
    history_step_seconds: int = 60,
) -> AnomalyDetectorAgent:
    """Build an Anomaly Detector agent with validated rules and optional history."""

    if history is not None and use_prometheus_history:
        raise ValueError("Provide either static history or Prometheus history, not both.")

    rules = DetectionRulesLoader(rules_path).load()

    engine = AnomalyDetectionEngine(
        threshold_rules=rules.threshold_rules,
        zscore_rules=rules.zscore_rules,
        ewma_rules=rules.ewma_rules,
        isolation_forest_rules=rules.isolation_forest_rules,
    )

    collector = MetricsCollector(prometheus_client)

    history_provider = None
    if use_prometheus_history:
        history_provider = PrometheusHistoryCollector(
            prometheus_client,
            window_seconds=history_window_seconds,
            step_seconds=history_step_seconds,
        )

    return AnomalyDetectorAgent(
        metrics_collector=collector,
        detection_engine=engine,
        history=history,
        history_provider=history_provider,
    )


def create_diagnostician_agent(
    *,
    health_provider: HealthProvider | None = None,
) -> DiagnosticianAgent:
    """Build a Diagnostician agent with optional infrastructure health."""

    return DiagnosticianAgent(
        health_provider=health_provider,
    )
