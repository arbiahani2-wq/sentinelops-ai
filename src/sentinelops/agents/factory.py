from collections.abc import Mapping
from pathlib import Path

from sentinelops.agents.anomaly_detector import AnomalyDetectorAgent
from sentinelops.agents.diagnostician import DiagnosticianAgent, HealthProvider
from sentinelops.agents.executor_control import ExecutorControlAgent
from sentinelops.agents.runbook_generator import (
    RunbookEnricherProtocol,
    RunbookGeneratorAgent,
)
from sentinelops.collectors.history import PrometheusHistoryCollector
from sentinelops.collectors.metrics import MetricsCollector, PrometheusQueryClient
from sentinelops.core.config import get_settings
from sentinelops.core.orchestrator import SentinelOpsOrchestrator
from sentinelops.core.rules_loader import DetectionRulesLoader
from sentinelops.llm import OllamaClient, RunbookEnricher
from sentinelops.ml.engine import AnomalyDetectionEngine, MetricHistory
from sentinelops.remediation.action_registry import ActionRegistry
from sentinelops.remediation.approval_gate import ApprovalGate
from sentinelops.remediation.execution_engine import ExecutionEngine
from sentinelops.remediation.executor_registry import (
    ActionExecutor,
    ExecutorRegistry,
)
from sentinelops.remediation.post_execution_verifier import (
    PostExecutionVerifier,
)
from sentinelops.remediation.runbook_catalog import RunbookCatalog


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
def create_runbook_generator_agent(
    *,
    catalog: RunbookCatalog | None = None,
    enricher: RunbookEnricherProtocol | None = None,
    action_registry: ActionRegistry | None = None,
) -> RunbookGeneratorAgent:
    """Build a Runbook Generator with optional LLM enrichment."""

    if enricher is None:
        settings = get_settings()

        if settings.ollama_enabled:
            client = OllamaClient(
                base_url=settings.ollama_base_url,
                model=settings.ollama_model,
                timeout_seconds=settings.ollama_timeout_seconds,
                num_predict=settings.ollama_num_predict,
            )
            enricher = RunbookEnricher(client)

    return RunbookGeneratorAgent(
        catalog=catalog,
        enricher=enricher,
        action_registry=action_registry,
    )

def create_executor_control_agent(
    *,
    action_registry: ActionRegistry,
    executors: Mapping[str, ActionExecutor] | None = None,
    approval_gate: ApprovalGate | None = None,
    health_provider: HealthProvider | None = None,
) -> ExecutorControlAgent:
    """Build Executor-Control with explicit execution dependencies."""

    executor_registry = ExecutorRegistry(action_registry)

    for action_ref, executor in (executors or {}).items():
        executor_registry.register(action_ref, executor)

    execution_engine = ExecutionEngine(
        action_registry=action_registry,
        executor_registry=executor_registry,
        approval_gate=approval_gate,
    )

    verifier = (
        PostExecutionVerifier(health_provider)
        if health_provider is not None
        else None
    )

    return ExecutorControlAgent(
        execution_engine=execution_engine,
        verifier=verifier,
    )


def create_sentinelops_orchestrator(
    prometheus_client: PrometheusQueryClient,
    *,
    rules_path: str | Path | None = None,
    history: MetricHistory | None = None,
    use_prometheus_history: bool = False,
    history_window_seconds: int = 3600,
    history_step_seconds: int = 60,
    health_provider: HealthProvider | None = None,
    catalog: RunbookCatalog | None = None,
    enricher: RunbookEnricherProtocol | None = None,
    action_registry: ActionRegistry | None = None,
    enable_executor_control: bool = False,
    executors: Mapping[str, ActionExecutor] | None = None,
    approval_gate: ApprovalGate | None = None,
    verification_health_provider: HealthProvider | None = None,
) -> SentinelOpsOrchestrator:
    """Build the complete SentinelOps deterministic pipeline."""

    shared_action_registry = (
        action_registry
        if action_registry is not None
        else ActionRegistry()
    )

    if not enable_executor_control and any(
        dependency is not None
        for dependency in (
            executors,
            approval_gate,
            verification_health_provider,
        )
    ):
        raise ValueError(
            "Executor-Control dependencies require "
            "enable_executor_control=True."
        )

    executor_control_agent = None

    if enable_executor_control:
        executor_control_agent = create_executor_control_agent(
            action_registry=shared_action_registry,
            executors=executors,
            approval_gate=approval_gate,
            health_provider=verification_health_provider,
        )

    anomaly_detector = create_anomaly_detector_agent(
        prometheus_client,
        rules_path=rules_path,
        history=history,
        use_prometheus_history=use_prometheus_history,
        history_window_seconds=history_window_seconds,
        history_step_seconds=history_step_seconds,
    )

    diagnostician = create_diagnostician_agent(
        health_provider=health_provider,
    )

    runbook_generator = create_runbook_generator_agent(
        catalog=catalog,
        enricher=enricher,
        action_registry=shared_action_registry,
    )

    return SentinelOpsOrchestrator(
        anomaly_detector=anomaly_detector,
        diagnostician=diagnostician,
        runbook_generator=runbook_generator,
        executor_control_agent=executor_control_agent,
    )
