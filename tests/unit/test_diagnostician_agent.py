from datetime import UTC, datetime

import pytest

from sentinelops.agents.diagnostician import (
    DiagnosticianAgent,
    DiagnosticianAgentError,
)
from sentinelops.models.agent import AnomalyDetectionReport
from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.health import (
    HealthCheck,
    HealthSnapshot,
    HealthStatus,
)
from sentinelops.models.metrics import MetricsSnapshot


class FakeHealthProvider:
    def __init__(self, snapshot=None, error=None):
        self.snapshot = snapshot or HealthSnapshot()
        self.error = error
        self.calls = 0

    async def collect(self):
        self.calls += 1

        if self.error:
            raise self.error

        return self.snapshot


def make_anomaly(
    resource_name="astronomy-db",
    metric_name="memory_utilization_ratio",
):
    return Anomaly(
        resource_type=ResourceType.CONTAINER,
        resource_name=resource_name,
        metric_name=metric_name,
        observed_value=0.843,
        threshold_value=0.80,
        detection_method=DetectionMethod.THRESHOLD,
        severity=AnomalySeverity.MEDIUM,
        message=f"Abnormal {metric_name}",
    )


def make_report(anomalies=None, execution_status="success"):
    now = datetime.now(UTC)

    return AnomalyDetectionReport(
        execution_status=execution_status,
        started_at=now,
        completed_at=now,
        duration_ms=10.0,
        metrics_snapshot=MetricsSnapshot(),
        anomalies=anomalies or [],
    )


@pytest.mark.asyncio
async def test_agent_produces_diagnostic_without_health_provider():
    agent = DiagnosticianAgent()

    result = await agent.run(
        make_report([make_anomaly()])
    )

    assert result.agent_name == "diagnostician"
    assert result.execution_status == "success"
    assert result.health_status == "not_configured"
    assert result.diagnostic_status == "findings"
    assert result.anomaly_count == 1
    assert result.hypotheses[0].code == "MEMORY_PRESSURE"


@pytest.mark.asyncio
async def test_agent_uses_health_provider():
    health = HealthSnapshot(
        components={
            "container:astronomy-db": HealthCheck(
                status=HealthStatus.UNHEALTHY,
                message="Container was killed due to OOM",
                details={"oom_killed": True},
            )
        }
    )

    provider = FakeHealthProvider(snapshot=health)
    agent = DiagnosticianAgent(health_provider=provider)

    result = await agent.run(
        make_report([make_anomaly()])
    )

    assert provider.calls == 1
    assert result.health_status == "available"
    assert result.execution_status == "success"
    assert result.hypotheses[0].confidence.value == "high"


@pytest.mark.asyncio
async def test_agent_continues_when_health_collection_fails():
    provider = FakeHealthProvider(
        error=ConnectionError("Docker unavailable")
    )

    agent = DiagnosticianAgent(health_provider=provider)

    result = await agent.run(
        make_report([make_anomaly()])
    )

    assert result.health_status == "unavailable"
    assert result.execution_status == "degraded"
    assert "Docker unavailable" in result.health_error
    assert result.diagnostic_status == "findings"
    assert result.hypotheses[0].confidence.value == "medium"


@pytest.mark.asyncio
async def test_agent_handles_report_without_anomalies():
    agent = DiagnosticianAgent()

    result = await agent.run(make_report())

    assert result.diagnostic_status == "no_anomalies"
    assert result.anomaly_count == 0
    assert result.hypotheses == []


@pytest.mark.asyncio
async def test_agent_propagates_degraded_input_status():
    agent = DiagnosticianAgent()

    result = await agent.run(
        make_report(
            [make_anomaly()],
            execution_status="degraded",
        )
    )

    assert result.execution_status == "degraded"
    assert result.diagnostic_status == "findings"


@pytest.mark.asyncio
async def test_agent_links_report_to_source_run():
    source_report = make_report([make_anomaly()])
    agent = DiagnosticianAgent()

    result = await agent.run(source_report)

    assert result.source_run_id == source_report.run_id


@pytest.mark.asyncio
async def test_agent_wraps_internal_diagnostic_errors():
    class FailingCorrelator:
        def correlate(self, report, health=None):
            raise RuntimeError("Unexpected correlation failure")

    agent = DiagnosticianAgent(correlator=FailingCorrelator())

    with pytest.raises(DiagnosticianAgentError) as error:
        await agent.run(make_report([make_anomaly()]))

    assert error.value.stage == "diagnosis"
    assert isinstance(error.value.__cause__, RuntimeError)


@pytest.mark.asyncio
async def test_health_collection_is_not_called_when_unconfigured():
    agent = DiagnosticianAgent()

    await agent.run(make_report([make_anomaly()]))

    assert agent._health_provider is None
